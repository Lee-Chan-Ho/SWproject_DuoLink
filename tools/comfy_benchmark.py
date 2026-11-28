"""Collect ComfyUI inventory and run explicit, sequential image experiments."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class RequestRejected(RuntimeError):
    """A definite client-side HTTP rejection; no retry is performed."""


class ExecutionFailed(RuntimeError):
    """ComfyUI history definitively reported an execution error."""


def save_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def request_json(base_url: str, route: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(base_url.rstrip("/") + route, data=data)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        exception = RequestRejected if error.code in (400, 422) else RuntimeError
        raise exception(f"HTTP {error.code}: {body}") from error


def inventory(base_url: str, output: Path) -> dict:
    nodes = request_json(base_url, "/object_info")
    model_nodes = ("CheckpointLoaderSimple", "UNETLoader", "CLIPLoader", "VAELoader")
    model_inputs = {
        name: nodes[name].get("input", {}).get("required", {})
        for name in model_nodes if name in nodes
    }
    result = {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "system": request_json(base_url, "/system_stats"),
        "queue": request_json(base_url, "/queue"),
        "model_inputs": model_inputs,
        "node_count": len(nodes),
        "background_removal_nodes": {
            name: {"module": node.get("python_module"), "category": node.get("category")}
            for name, node in nodes.items()
            if any(term in name.lower() for term in ("removebackground", "rembg", "biref"))
        },
    }
    save_json(output / "inventory.json", result)
    save_json(output / "object_info.json", nodes)
    return result


def build_workflow(case: dict, model: dict, prefix: str) -> dict:
    width, height = case["width"], case["height"]
    if not isinstance(width, int) or not isinstance(height, int):
        raise ValueError("Image dimensions must be integers")
    if min(width, height) < 64 or max(width, height) > 2048 or width % 16 or height % 16:
        raise ValueError("Experiment dimensions must be multiples of 16 between 64 and 2048")
    if case.get("kind") == "composite":
        return {
            "1": {"class_type": "LoadImage", "inputs": {"image": case["background_image"]}},
            "2": {"class_type": "LoadImage", "inputs": {"image": case["character_image"]}},
            "3": {"class_type": "JoinImageWithAlpha", "inputs": {
                "image": ["2", 0], "alpha": ["2", 1]}},
            "4": {"class_type": "ImageScale", "inputs": {
                "image": ["3", 0], "upscale_method": "bicubic", "width": case["sprite_width"],
                "height": case["sprite_height"], "crop": "disabled"}},
            "5": {"class_type": "ImageToMask", "inputs": {"image": ["4", 0], "channel": "alpha"}},
            "6": {"class_type": "ImageCompositeMasked", "inputs": {
                "destination": ["1", 0], "source": ["4", 0], "mask": ["5", 0],
                "x": case["x"], "y": case["y"], "resize_source": False}},
            "10": {"class_type": "SaveImage", "inputs": {
                "images": ["6", 0], "filename_prefix": prefix + "_composite"}},
        }
    workflow = {
        "1": {"class_type": "UNETLoader", "inputs": {
            "unet_name": model["unet"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": model["clip"], "type": "lumina2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": model["vae"]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {
            "text": case["prompt"], "clip": ["2", 0]}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "6": {"class_type": "EmptySD3LatentImage", "inputs": {
            "width": width, "height": height, "batch_size": 1}},
        "7": {"class_type": "ModelSamplingAuraFlow", "inputs": {
            "model": ["1", 0], "shift": 3.0}},
        "8": {"class_type": "KSampler", "inputs": {
            "model": ["7", 0], "seed": case["seed"], "steps": 8, "cfg": 1.0,
            "sampler_name": "res_multistep", "scheduler": "simple",
            "positive": ["4", 0], "negative": ["5", 0],
            "latent_image": ["6", 0], "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {
            "samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {
            "images": ["9", 0], "filename_prefix": prefix}},
    }
    if case.get("reference_image"):
        denoise = case.get("denoise", 0.5)
        if not isinstance(denoise, (int, float)) or not 0 < denoise <= 1:
            raise ValueError("Reference-image denoise must be between 0 (exclusive) and 1")
        workflow.update({
            "16": {"class_type": "LoadImage", "inputs": {"image": case["reference_image"]}},
            "17": {"class_type": "ImageScale", "inputs": {
                "image": ["16", 0], "upscale_method": "bicubic", "width": width,
                "height": height, "crop": "disabled"}},
            "18": {"class_type": "VAEEncode", "inputs": {"pixels": ["17", 0], "vae": ["3", 0]}},
        })
        workflow["8"]["inputs"].update(latent_image=["18", 0], denoise=denoise)
    if case.get("remove_background"):
        workflow.update({
            "11": {"class_type": "LoadBackgroundRemovalModel", "inputs": {
                "bg_removal_name": model["background_removal"]}},
            "12": {"class_type": "RemoveBackground", "inputs": {
                "bg_removal_model": ["11", 0], "image": ["9", 0]}},
            # JoinImageWithAlpha expects inverse alpha (ComfyUI mask convention).
            "13": {"class_type": "InvertMask", "inputs": {"mask": ["12", 0]}},
            "14": {"class_type": "JoinImageWithAlpha", "inputs": {
                "image": ["9", 0], "alpha": ["13", 0]}},
            "15": {"class_type": "SaveImage", "inputs": {
                "images": ["14", 0], "filename_prefix": prefix + "_rgba"}},
        })
    return workflow


def gpu_sampler(stop: threading.Event, samples: list[dict]) -> None:
    while not stop.is_set():
        try:
            process = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu,temperature.gpu",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if process.returncode == 0:
                values = process.stdout.splitlines()[0].split(",")
                samples.append({
                    "at": time.time(), "memory_used_mib": int(values[0].strip()),
                    "utilization_percent": int(values[1].strip()),
                    "temperature_c": int(values[2].strip()),
                })
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            pass
        stop.wait(1)


def image_metrics(data: bytes) -> dict:
    from PIL import Image

    with Image.open(io.BytesIO(data)) as picture:
        picture.load()
        result = {"format": picture.format, "size": list(picture.size), "mode": picture.mode}
        if "A" in picture.getbands():
            result["alpha_extrema"] = list(picture.getchannel("A").getextrema())
        else:
            result["alpha_extrema"] = None
        result["has_transparent_pixels"] = (
            result["alpha_extrema"] is not None and result["alpha_extrema"][0] < 255
        )
        return result


def run_case(base_url: str, case: dict, model: dict, output: Path, timeout: int) -> dict:
    queue = request_json(base_url, "/queue")
    if queue.get("queue_running") or queue.get("queue_pending"):
        raise RuntimeError("ComfyUI has existing work. Wait before submitting this experiment.")
    run_id = uuid.uuid4().hex
    folder = output / run_id
    folder.mkdir(parents=True)
    prompt_id = str(uuid.uuid4())
    workflow = build_workflow(case, model, "duolink/" + run_id)
    result = {
        "run_id": run_id, "case": case, "model": model,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "mode": "REAL_LOCAL_PREFLIGHT",
        "comparison_scope": "layer composite preflight" if case.get("kind") == "composite" else "same installed model; prompt/postprocess exploration",
        "prompt_id": prompt_id,
        "workflow_sha256": hashlib.sha256(
            json.dumps(workflow, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "status": "SUBMITTING", "files": [], "limitations": [
            "Single-model preflight does not rank style-specific model candidates.",
            "Reference image and background removal are case-specific; img2img does not guarantee identity.",
            "GPU samples are whole-device measurements, not process-only allocation.",
        ],
    }
    save_json(folder / "workflow.json", workflow)
    save_json(folder / "result.json", result)
    started = time.perf_counter()
    samples: list[dict] = []
    stop = threading.Event()
    monitor = threading.Thread(target=gpu_sampler, args=(stop, samples), daemon=True)
    monitor.start()
    stage = "SUBMITTING"
    try:
        response = request_json(base_url, "/prompt", {
            "prompt": workflow, "prompt_id": prompt_id,
            "client_id": run_id, "extra_data": {"duolink_run_id": run_id},
        })
        prompt_id = response["prompt_id"]
        result.update(prompt_id=prompt_id, status="RUNNING", submission=response)
        save_json(folder / "result.json", result)
        stage = "RUNNING"
        history = {}
        while time.perf_counter() - started < timeout:
            history = request_json(base_url, "/history/" + prompt_id).get(prompt_id, {})
            if history:
                break
            stop.wait(1)
        if not history:
            result["status"] = "TIMED_OUT_RECONCILIATION_REQUIRED"
            return result
        save_json(folder / "history.json", history)
        if history.get("status", {}).get("status_str") == "error":
            raise ExecutionFailed("ComfyUI execution failed; inspect history.json")
        stage = "VALIDATING_OUTPUT"
        images = [
            {**item, "output_node": node_id}
            for node_id, node in history.get("outputs", {}).items()
            for item in node.get("images", [])
        ]
        if not images:
            raise RuntimeError("Completed history has no image outputs")
        stage = "DOWNLOADING"
        result["generation_roundtrip_seconds"] = time.perf_counter() - started
        for index, image in enumerate(images):
            query = urlencode({
                "filename": image["filename"], "subfolder": image.get("subfolder", ""),
                "type": image.get("type", "output"),
            })
            with urlopen(base_url.rstrip("/") + "/view?" + query, timeout=30) as response:
                data = response.read()
            # Server-provided filenames never become local paths.
            destination = folder / f"image_{index:02d}.png"
            metrics = image_metrics(data)
            destination.write_bytes(data)
            result["files"].append({
                "path": destination.name, "bytes": len(data), "output_node": image["output_node"],
                "sha256": hashlib.sha256(data).hexdigest(), **metrics,
            })
        result["status"] = "REVIEW_PENDING"
    except RequestRejected as error:
        result["status"] = ("REJECTED" if stage == "SUBMITTING" else
                            "EXECUTION_UNKNOWN" if stage == "RUNNING" else "FAILED")
        result["error"] = f"{type(error).__name__}: {error}"
    except Exception as error:
        result["status"] = ("SUBMISSION_UNKNOWN" if stage == "SUBMITTING" else
                            "EXECUTION_UNKNOWN" if stage == "RUNNING" and not isinstance(error, ExecutionFailed)
                            else "FAILED")
        result["error"] = f"{type(error).__name__}: {error}"
    finally:
        stop.set()
        monitor.join(timeout=6)
        result["total_seconds"] = time.perf_counter() - started
        result["gpu_sample_count"] = len(samples)
        result["peak_device_memory_mib"] = max(
            (sample["memory_used_mib"] for sample in samples), default=None
        )
        result["peak_device_utilization_percent"] = max(
            (sample["utilization_percent"] for sample in samples), default=None
        )
        save_json(folder / "gpu_samples.json", samples)
        save_json(folder / "result.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("inventory", "run"))
    parser.add_argument("--base-url", default="http://127.0.0.1:8188")
    parser.add_argument("--output", type=Path, default=Path(".local/benchmark"))
    parser.add_argument("--config", type=Path, default=Path("experiments/style_preflight.json"))
    parser.add_argument("--case", help="Run one explicit case ID")
    parser.add_argument("--timeout", type=int, default=900)
    arguments = parser.parse_args()
    arguments.output = arguments.output.resolve()
    if arguments.command == "inventory":
        result = inventory(arguments.base_url, arguments.output)
        print(json.dumps({"inventory": str(arguments.output / "inventory.json"),
                          "node_count": result["node_count"]}, ensure_ascii=False))
        return 0
    config = json.loads(arguments.config.read_text(encoding="utf-8-sig"))
    cases = config["cases"]
    if arguments.case:
        cases = [case for case in cases if case["id"] == arguments.case]
    if not cases:
        parser.error("No matching cases")
    failed = False
    for case in cases:
        result = run_case(arguments.base_url, case, config["model"],
                          arguments.output, arguments.timeout)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        if result["status"] != "REVIEW_PENDING":
            failed = True
            # Uncertain or failed GPU execution is reconciled before another submission.
            break
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
