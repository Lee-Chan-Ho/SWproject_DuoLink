import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from comfy_benchmark import RequestRejected, build_workflow, image_metrics, run_case


CASE = {"id": "test", "width": 64, "height": 64, "seed": 1, "prompt": "test"}
MODEL = {"unet": "model.safetensors", "clip": "clip.safetensors", "vae": "vae.safetensors"}


class BenchmarkTests(unittest.TestCase):
    def test_rejects_unsupported_dimensions(self):
        for width in (63, 65, 2064, "64"):
            with self.subTest(width=width), self.assertRaises(ValueError):
                build_workflow({**CASE, "width": width}, MODEL, "test")

    def test_decodes_alpha_content_instead_of_trusting_extension(self):
        for alpha, expected in ((255, False), (0, True)):
            data = io.BytesIO()
            Image.new("RGBA", (2, 2), (0, 0, 0, alpha)).save(data, format="PNG")
            self.assertEqual(image_metrics(data.getvalue())["has_transparent_pixels"], expected)
        with self.assertRaises(Exception):
            image_metrics(b"not an image")

    def test_occupied_queue_is_never_submitted(self):
        with tempfile.TemporaryDirectory() as temporary, patch(
            "comfy_benchmark.request_json", return_value={"queue_running": [[1]]}
        ) as request:
            with self.assertRaises(RuntimeError):
                run_case("http://localhost", CASE, MODEL, Path(temporary), 1)
            self.assertEqual(request.call_count, 1)

    def test_ambiguous_submission_is_persisted_without_retry(self):
        for error, status in ((TimeoutError("lost response"), "SUBMISSION_UNKNOWN"),
                              (RequestRejected("invalid graph"), "REJECTED")):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as temporary:
                with patch("comfy_benchmark.request_json", side_effect=[{}, error]) as request, patch(
                    "comfy_benchmark.gpu_sampler"
                ):
                    result = run_case("http://localhost", CASE, MODEL, Path(temporary), 1)
                self.assertEqual(result["status"], status)
                self.assertEqual(request.call_count, 2)
                self.assertTrue((Path(temporary) / result["run_id"] / "result.json").is_file())

    def test_lost_history_response_does_not_claim_gpu_execution_failed(self):
        with tempfile.TemporaryDirectory() as temporary, patch(
            "comfy_benchmark.request_json", side_effect=[{}, {"prompt_id": "accepted"}, TimeoutError()]
        ) as request, patch("comfy_benchmark.gpu_sampler"):
            result = run_case("http://localhost", CASE, MODEL, Path(temporary), 1)
            self.assertEqual(result["status"], "EXECUTION_UNKNOWN")
            self.assertEqual(result["prompt_id"], "accepted")
            self.assertEqual(request.call_count, 3)

    def test_history_execution_error_is_definite_failure(self):
        history = {"accepted": {"status": {"status_str": "error"}}}
        with tempfile.TemporaryDirectory() as temporary, patch(
            "comfy_benchmark.request_json", side_effect=[{}, {"prompt_id": "accepted"}, history]
        ), patch("comfy_benchmark.gpu_sampler"):
            result = run_case("http://localhost", CASE, MODEL, Path(temporary), 1)
            self.assertEqual(result["status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
