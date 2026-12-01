"""Export local experiment records as a review gallery and CSV; never approve images."""
import argparse
import csv
import html
import json
from pathlib import Path
from urllib.parse import quote


def export(folder: Path) -> int:
    records = [(path.parent.name, json.loads(path.read_text(encoding="utf-8")))
               for path in sorted(folder.glob("*/result.json"))]
    records.sort(key=lambda entry: (entry[1]["case"]["id"], entry[1]["started_at"]))
    fields = ["case", "run_id", "status", "width", "height", "total_seconds",
              "generation_roundtrip_seconds", "peak_device_memory_mib", "bytes",
              "has_transparent_pixels"]
    cards = []
    with (folder / "summary.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for run_folder, record in records:
            case = record["case"]
            files = record.get("files", [])
            writer.writerow({
                "case": case["id"], "run_id": record["run_id"], "status": record["status"],
                "width": case["width"], "height": case["height"],
                **{key: record.get(key) for key in fields[5:8]},
                "bytes": sum(item["bytes"] for item in files),
                "has_transparent_pixels": any(item.get("has_transparent_pixels", False) for item in files),
            })
            # Report links stay inside the corresponding run folder.
            run_id = record["run_id"]
            if len(run_id) != 32 or any(letter not in "0123456789abcdef" for letter in run_id):
                raise ValueError("Invalid run identifier")
            filenames = [item.get("path", f"image_{index:02d}.png")
                         for index, item in enumerate(files)]
            if any("/" in name or "\\" in name or not name.endswith(".png")
                   for name in filenames):
                raise ValueError("Invalid image filename")
            picture = "".join(
                f'<figure><img loading="lazy" src="{quote(run_folder)}/{quote(name)}" alt="Generated candidate">'
                f'<figcaption>{html.escape(item["mode"])} · {item["bytes"]} bytes · '
                f'alpha={html.escape(str(item.get("alpha_extrema")))}</figcaption></figure>'
                for name, item in zip(filenames, files)
            )
            seconds = record.get("total_seconds", 0)
            cards.append(f'<article><h2>{html.escape(case["id"])}</h2>{picture}'
                         f'<p>{case["width"]} × {case["height"]} · {seconds:.2f}s · '
                         f'{record.get("peak_device_memory_mib")} MiB</p>'
                         f'<p>{html.escape(record["status"])}</p>'
                         f'<details><summary>Prompt</summary>{html.escape(case["prompt"])}</details></article>')
    document = '''<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DUOLINK 생성 예비 실험</title><style>
body{font:16px system-ui;background:#f4f5f8;color:#182030;margin:24px auto;max-width:1440px;padding:16px}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px}
article{background:white;border:1px solid #ccd2df;border-radius:12px;padding:16px}
h2{font-size:18px}figure{margin:12px 0}img{width:100%;height:420px;object-fit:contain;background:repeating-conic-gradient(#ddd 0% 25%,#fff 0% 50%) 0 / 20px 20px}details{line-height:1.5}
</style><h1>DUOLINK 이미지 예비 실험 · 2026-11-25</h1>
<p>Z-Image-Turbo 단일 모델의 생성·후처리 및 기존 자산 합성 예비 검증입니다. 스타일 최종 선정·품질 승인은 대기 상태입니다.</p>
<p>시간은 API 제출부터 이미지 다운로드·검증까지입니다. 배경 제거를 설정한 케이스는 그 처리 시간도 포함하며 사람의 품질 검토 시간은 제외합니다.
VRAM은 1초 간격 GPU 전체 장치 샘플의 최댓값입니다. 단일 시행으로 속도 우열을 판단하지 않습니다.</p><main>'''
    (folder / "report.html").write_text(document + "".join(cards) + "</main></html>", encoding="utf-8")
    return len(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(".local/benchmark"))
    args = parser.parse_args()
    print(f"Exported {export(args.input)} runs to {args.input / 'report.html'}")
