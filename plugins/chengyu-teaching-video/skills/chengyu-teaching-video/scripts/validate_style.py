from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from compose_video import discover_sequence, meta_font, load_job
from scene_audit import Motion, KEYS


SKILL_ROOT = Path(__file__).resolve().parent.parent
REFERENCE_PATHS = [
    SKILL_ROOT / "assets" / "style-reference-family.png",
    SKILL_ROOT / "assets" / "style-reference-elephant.png",
    SKILL_ROOT / "assets" / "style-reference-rabbit.png",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--panel-frames", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--input", type=Path, help="以课程词数核对目录数量")
    return parser.parse_args()


def metrics(image: Image.Image) -> dict[str, float]:
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    laplacian = cv2.Laplacian(gray, cv2.CV_32F)
    return {
        "lab_l": float(lab[:, :, 0].mean()),
        "lab_a": float(lab[:, :, 1].mean()),
        "lab_b": float(lab[:, :, 2].mean()),
        "saturation": float(hsv[:, :, 1].mean()),
        "contrast": float(gray.std()),
        "fine_texture": float(np.mean(np.abs(laplacian))),
    }


def envelope(reference_metrics: list[dict[str, float]]) -> dict[str, tuple[float, float]]:
    tolerances = {
        "lab_l": 20.0,
        "lab_a": 11.0,
        "lab_b": 14.0,
        "saturation": 30.0,
        "contrast": 18.0,
        "fine_texture": 8.0,
    }
    result = {}
    for key, tolerance in tolerances.items():
        values = [item[key] for item in reference_metrics]
        result[key] = (min(values) - tolerance, max(values) + tolerance)
    return result


def main():
    args = parse_args()
    ids = sorted(int(p.name) for p in args.panel_frames.iterdir() if p.is_dir() and p.name.isdecimal())
    n = len(load_job(args.input)["items"]) if args.input else len(ids)
    if n not in (2,3,4) or ids != list(range(1,n+1)):
        raise ValueError(f"栏位不完整: {ids}, 预期 {n} 栏")
    if args.output_dir.exists():
        raise FileExistsError(args.output_dir)
    ref = [Image.open(p).convert("RGB") for p in REFERENCE_PATHS]
    bounds = envelope([metrics(x) for x in ref])
    panels = []
    sheet = Image.new("RGB", (1600, (n+1)*291), "#f8f6ef")
    draw = ImageDraw.Draw(sheet)
    def row(i, label, samples):
        draw.text((8,291*i+2),label,font=meta_font(20),fill="#26382d")
        for col,sample in enumerate(samples):
            x = ImageOps.contain(sample,(318,256),method=Image.Resampling.LANCZOS)
            sheet.paste(x,(320*col+(320-x.width)//2,291*i+32+(256-x.height)//2))
    row(0,"参考：人物 / 河岸 / 森林",ref)
    for i in ids:
        paths = discover_sequence(args.panel_frames/str(i))
        track = Motion()
        failed, samples = {}, []
        for k,p in enumerate(paths):
            with Image.open(p) as frame:
                rgb = frame.convert("RGB")
            track.add(np.asarray(rgb))
            stats = metrics(rgb)
            fields = [key for key,(lo,hi) in bounds.items() if not lo <= stats[key] <= hi]
            if fields:
                failed[k] = fields
            if k in KEYS:
                samples.append(rgb)
        row(i,f"第 {i} 栏 ｜ 帧 {KEYS}",samples)
        panels.append(dict(panel=i, frames=len(paths), numeric_gate=not failed,
                           outside_reference=failed, **track.result()))
    report = dict(panels=panels, reference_envelope=bounds, manual_review_required=True,
                  numeric_gate=all(p["numeric_gate"] for p in panels),
                  motion_gate=all(p["motion_gate"] for p in panels))
    args.output_dir.mkdir(parents=True)
    (args.output_dir/"style-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    sheet.save(args.output_dir/"style-contact-sheet.jpg", quality=95)
    print(f"{n} 栏，仍须人工复核；{args.output_dir}")
    if not report["numeric_gate"] or not report["motion_gate"]:
        raise SystemExit(2)


if __name__=="__main__":
    main()
