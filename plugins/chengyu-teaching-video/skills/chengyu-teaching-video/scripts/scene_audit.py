"""Read the distributed MP4, not the production frames. No semantic auto-pass."""
import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from compose_video import (LAYOUTS, WIDTH, HEIGHT, FRAME_COUNT, FPS, TOP,
                           LEFT, ART_WIDTH, meta_font, load_job)

KEYS = (0, 22, 45, 67, 89)


def boxes(n):
    spec = LAYOUTS[n]
    for i in range(n):
        y = TOP + spec["step"] * i + spec["image_offset"]
        yield (LEFT, y, LEFT+ART_WIDTH, y+spec["image_height"])


class Motion:
    """Heuristic: ignore tiny codec noise; flag holds, not semantic correctness."""
    def __init__(self):
        self.last = None
        self.change = []

    def add(self, rgb):
        small = cv2.resize(rgb, (320, 148), interpolation=cv2.INTER_AREA)
        if self.last is not None:
            changed = np.any(cv2.absdiff(small, self.last)>9, axis=2)
            self.change.append(int(changed.sum()))
        self.last = small

    def result(self):
        run = longest = 0
        for cnt in self.change:
            run = run+1 if cnt < 12 else 0
            longest = max(run, longest)
        active = sum(c>=12 for c in self.change)
        return dict(active_transitions=active, max_still_transitions=longest,
                    changed_cells=self.change, motion_gate=bool(active >= 8 and longest < 23))


def inspect(video, job, out):
    if out.exists():
        raise FileExistsError(out)
    items = job["items"]
    rects = list(boxes(len(items)))
    digest = hashlib.sha256(video.read_bytes()).hexdigest()
    cap = cv2.VideoCapture(str(video))
    motion = [Motion() for _ in items]
    frames, count = {}, 0
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        codec = int(cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4,"little").decode("ascii","replace").lower()
        if abs(fps-FPS) > 0.001 or codec not in ("avc1","h264","x264"):
            raise ValueError(f"fps={fps}, codec={codec}")
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            if bgr.shape != (HEIGHT, WIDTH, 3) or count >= FRAME_COUNT:
                raise ValueError(f"invalid frame: {count} {bgr.shape}")
            for track, (x,y,r,b) in zip(motion, rects):
                track.add(bgr[y:b,x:r])
            if count in KEYS:
                frames[count] = Image.fromarray(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB))
            count += 1
    finally:
        cap.release()
    if count != FRAME_COUNT or hashlib.sha256(video.read_bytes()).hexdigest()!=digest:
        raise ValueError(f"源片变化或帧数异常：{count}")
    out.mkdir(parents=True)
    plots = Image.new("RGB", (1080, 640))
    for i,t in enumerate((0,45,89)):
        plots.paste(frames[t].resize((360,640),Image.Resampling.LANCZOS), (360*i,0))
    plots.save(out/"decoded.jpg", quality=95)
    course = job.get("course_id") or video.stem.split("_")[0]
    panels = []
    w = 322
    h = round((rects[0][3]-rects[0][1])*w/ART_WIDTH)
    contact = Image.new("RGB",(len(KEYS)*w,len(items)*(h+42)), "#faf7ee")
    pen = ImageDraw.Draw(contact)
    for i, (item,rect,track) in enumerate(zip(items,rects,motion)):
        y = i*(h+42)
        label = f"{course} · {i+1}  {item['idiom']} ｜ {item['meaning']}"
        pen.text((10,y+4),label,font=meta_font(21),fill="#25352d")
        for j,k in enumerate(KEYS):
            contact.paste(frames[k].crop(rect).resize((w,h),Image.Resampling.LANCZOS),(w*j,y+40))
        panels.append(dict(index=i+1, term=item["idiom"], meaning=item["meaning"],
                           box=rect, **track.result()))
    contact.save(out/"scenes.jpg",quality=95,subsampling=0)
    result = dict(course=course, file=video.name, sha256=digest, fps=fps, frames=count,
                  duration=count/fps, width=WIDTH, height=HEIGHT, codec=codec,
                  samples=KEYS, panels=panels, manual_review_required=True,
                  motion_gate=all(x["motion_gate"] for x in panels))
    (out/"audit.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("video", "input", "output-dir"):
        parser.add_argument("--"+field, type=Path, required=True)
    args = parser.parse_args()
    result = inspect(args.video, load_job(args.input), args.output_dir)
    print(result["course"],"待逐栏复核",args.output_dir)
    if not result["motion_gate"]:
        raise SystemExit(2)
