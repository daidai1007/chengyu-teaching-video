from __future__ import annotations

import argparse
import json
import os
import tempfile
from functools import lru_cache
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


WIDTH, HEIGHT = 1080, 1920
FPS, FRAME_COUNT = 15, 90
LEFT, RIGHT, TOP, ART_WIDTH = 113, 113, 113, 854
IVORY = (249, 250, 245)
INK = (18, 18, 15)
SEPARATOR_WIDTH = 2

LAYOUTS = {
    2: {
        "idiom_size": 65,
        "meta_size": 29,
        "body_max": 38,
        "body_min": 30,
        "body_offset": 80,
        "image_offset": 126,
        "image_height": 700,
        "step": 861,
    },
    3: {
        "idiom_size": 61,
        "meta_size": 25,
        "body_max": 36,
        "body_min": 29,
        "body_offset": 72,
        "image_offset": 126,
        "image_height": 417,
        "step": 566,
    },
    4: {
        "idiom_size": 49,
        "meta_size": 20,
        "body_max": 29,
        "body_min": 24,
        "body_offset": 58,
        "image_offset": 104,
        "image_height": 296,
        "step": 421,
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--panel-frames", type=Path)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--ffmpeg", type=Path, help="FFmpeg 可执行文件绝对路径")
    parser.add_argument("--output-dir", required=False, type=Path)
    return parser.parse_args()


def load_job(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = data.get("items")
    if not isinstance(items, list) or len(items) not in {2, 3, 4}:
        raise ValueError("items 必须包含两至四个成语。")
    for item in items:
        if not str(item.get("idiom", "")).strip():
            raise ValueError("idiom 不能为空。")
        if not str(item.get("pinyin", "")).strip():
            raise ValueError("pinyin 不能为空。")
        if str(item.get("sentiment", "")).strip() not in {"中性", "褒义", "贬义"}:
            raise ValueError("sentiment 只能是中性、褒义或贬义。")
        if not str(item.get("meaning", "")).strip():
            raise ValueError("meaning 不能为空。")
    return data


def safe_stem(text: str) -> str:
    text = re.sub(r'[<>:"/\\|?*]+', "_", text).strip(" .")
    return text or "成语教学视频"


def choose_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont:
    for candidate in candidates:
        path = Path(candidate)
        if path.exists():
            return ImageFont.truetype(str(path), size)
    raise FileNotFoundError(f"缺少指定字体: {candidates[0]}")


@lru_cache(maxsize=64)
def title_font(size: int) -> ImageFont.FreeTypeFont:
    return choose_font(
        [
            r"C:\Windows\Fonts\simsun.ttc",
            "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
        ],
        size,
    )


@lru_cache(maxsize=64)
def meta_font(size: int) -> ImageFont.FreeTypeFont:
    return choose_font(
        [
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ],
        size,
    )


@lru_cache(maxsize=64)
def body_font(size: int) -> ImageFont.FreeTypeFont:
    return choose_font(
        [
            r"C:\Windows\Fonts\simsun.ttc",
            r"C:\Windows\Fonts\STSONG.TTF",
            r"C:\Windows\Fonts\msyh.ttc",
            "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
        ],
        size,
    )


def tokenize(text: str) -> list[str]:
    return re.findall(r"_{3,}|[A-Za-z0-9]+|.", text, flags=re.S)


def wrap_tokens(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    lines: list[str] = []
    current = ""
    for token in tokenize(text):
        trial = current + token
        width = draw.textbbox((0, 0), trial, font=font)[2]
        if current and width > max_width:
            lines.append(current)
            current = token
        else:
            current = trial
    if current:
        lines.append(current)
    return lines


def fit_body(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_size: int,
    min_size: int,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    for size in range(max_size, min_size - 1, -1):
        font = body_font(size)
        lines = wrap_tokens(draw, text, font, ART_WIDTH)
        if len(lines) == 1 and draw.textlength(text,font=font) <= ART_WIDTH:
            return font, lines
    font = body_font(min_size)
    return font, wrap_tokens(draw, text, font, ART_WIDTH)


def text_extent(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    stroke_width: int = 0,
) -> tuple[int, int, tuple[int, int, int, int]]:
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    return bbox[2] - bbox[0], bbox[3] - bbox[1], bbox


def draw_title_row(
    draw: ImageDraw.ImageDraw,
    item: dict,
    y: int,
    idiom_size: int,
    meta_size: int,
) -> None:
    idiom = str(item["idiom"]).strip()
    pinyin = f"（{str(item['pinyin']).strip()}）"
    sentiment = f"【{str(item['sentiment']).strip()}】"
    parts = (
        (idiom, title_font(idiom_size), 1),
        (pinyin, meta_font(meta_size), 0),
        (sentiment, meta_font(meta_size), 0),
    )
    metrics = [text_extent(draw, text, font, stroke) for text, font, stroke in parts]
    total_width = sum(metric[0] for metric in metrics) + 36
    if total_width > ART_WIDTH:
        raise ValueError(
            f"标题行超过{ART_WIDTH}px安全宽度：{idiom}（{item['pinyin']}）【{item['sentiment']}】"
        )
    line_height = max(metric[1] for metric in metrics)
    x = LEFT
    for index, ((text, font, stroke), (width, height, bbox)) in enumerate(zip(parts, metrics)):
        draw_y = y + (line_height - height) / 2 - bbox[1]
        draw.text(
            (x - bbox[0], draw_y),
            text,
            fill=INK,
            font=font,
            stroke_width=stroke,
            stroke_fill=INK,
        )
        x += width
        if index < 2:
            x += 18


def discover_sequence(folder: Path) -> list[Path]:
    if not folder.exists():
        raise FileNotFoundError(f"缺少画面目录：{folder}")
    paths = sorted(
        p
        for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )
    if [p.name for p in paths] != [f"{i:03d}.png" for i in range(FRAME_COUNT)]:
        raise ValueError(f"{folder} 需要连续的 000.png 至 089.png，不能补静帧")
    return paths


def sequence_frame(paths: list[Path], frame_index: int) -> Image.Image:
    if len(paths) != FRAME_COUNT:
        raise ValueError("帧数不是90")
    with Image.open(paths[frame_index]) as image:
        return image.convert("RGB").copy()


def render_frame(job: dict, sequences: list[list[Path]], frame_index: int) -> Image.Image:
    canvas = Image.new("RGB", (WIDTH, HEIGHT), IVORY)
    draw = ImageDraw.Draw(canvas)
    item_count = len(job["items"])
    layout = LAYOUTS[item_count]

    for index, item in enumerate(job["items"]):
        title_y = TOP + index * layout["step"]
        body_y = title_y + layout["body_offset"]
        image_y = title_y + layout["image_offset"]
        image_height = layout["image_height"]

        draw_title_row(
            draw,
            item,
            title_y,
            layout["idiom_size"],
            layout["meta_size"],
        )
        font, lines = fit_body(
            draw,
            caption(item),
            layout["body_max"],
            layout["body_min"],
        )
        line_height = font.size + 7
        if len(lines) > 1 and body_y + len(lines) * line_height > image_y - 4:
            raise ValueError(f"释义无法在标题与插画之间安全排入：{item['idiom']}")
        for line_index, line in enumerate(lines):
            draw.text((LEFT, body_y + line_index * line_height), line, fill=INK, font=font, anchor="lt")

        panel = sequence_frame(sequences[index], frame_index)
        panel = ImageOps.fit(
            panel,
            (ART_WIDTH, image_height),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
        canvas.paste(panel, (LEFT, image_y))

        if index < item_count - 1:
            separator_y = image_y + image_height + 11
            draw.line(
                (LEFT, separator_y, LEFT + ART_WIDTH - 1, separator_y),
                fill=INK,
                width=SEPARATOR_WIDTH,
            )
    return canvas


def caption(item):
    return re.sub(r"\s+", "", str(item.get("display_meaning", item["meaning"]))).replace("侧重侧重","侧重")


def preflight(job):
    draw = ImageDraw.Draw(Image.new("RGB", (WIDTH, HEIGHT)))
    ly = LAYOUTS[len(job["items"])]
    problems = []
    for n,item in enumerate(job["items"], 1):
        try:
            draw_title_row(draw,item,TOP,ly["idiom_size"],ly["meta_size"])
            content = caption(item)
            font, lines = fit_body(draw,content,ly["body_max"],ly["body_min"])
            if (not content or len(lines) != 1 or draw.textlength(content,font=font) > ART_WIDTH or
                    draw.textbbox((0,0),content,font=font,anchor="lt")[3] > ly["image_offset"]-ly["body_offset"]-4):
                raise ValueError(f"请核对 display_meaning；原文保留，建议最多 {ART_WIDTH//ly['body_min']} 个全角字")
        except ValueError as exc:
            problems.append(f"第{n}栏 {item['idiom']}：{exc}")
    return problems


def require_review(job):
    r = job.get("review") or {}
    if (not job.get("course_id") or r.get("course_id") != job["course_id"] or
            r.get("background_story_approved") is not True or not isinstance(r.get("evidence"),str)
            or not r["evidence"].strip()):
        raise ValueError("缺少当前组背景故事的明确用户通过记录，停止合成")


def ffmpeg_path():
    options = [os.environ.get("IMAGEIO_FFMPEG_EXE"),shutil.which("ffmpeg")]
    try:
        import imageio_ffmpeg
        options.append(imageio_ffmpeg.get_ffmpeg_exe())
    except (RuntimeError, ImportError):
        pass
    for option in options:
        if option and Path(option).is_file():
            return str(option)
    raise FileNotFoundError("未找到 FFmpeg；请配置 IMAGEIO_FFMPEG_EXE")


def encode(frames, path):
    command = [ffmpeg_path(), "-v", "error", "-n", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264",
               "-threads", "3", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
        for frame in frames:
            if frame.mode!="RGB" or frame.size!=(WIDTH, HEIGHT):
                raise ValueError("RGB frame size")
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("FFmpeg H.264 编码失败")


def main():
    args = parse_args()
    job = load_job(args.input)
    problems = preflight(job)
    if problems:
        raise SystemExit("\n".join(problems))
    if args.preflight_only:
        print("排版预检通过")
        return
    require_review(job)
    if args.ffmpeg:
        if not args.ffmpeg.is_absolute() or not args.ffmpeg.is_file():
            raise FileNotFoundError(args.ffmpeg)
        os.environ["IMAGEIO_FFMPEG_EXE"] = str(args.ffmpeg)
    if not args.panel_frames or not args.output_dir:
        raise ValueError("缺少帧目录或新输出目录")
    if args.output_dir.exists():
        raise FileExistsError(args.output_dir)
    seq = [discover_sequence(args.panel_frames / str(i+1)) for i in range(len(job["items"]))]
    default = str(job.get("category","成语"))+"教学_"+"_".join(x["idiom"] for x in job["items"])
    stem = safe_stem(str(job.get("output_stem") or default))
    from scene_audit import inspect
    args.output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output_dir.parent) as tmp:
        dest = Path(tmp)/(stem+".mp4")
        encode((render_frame(job,seq,i) for i in range(FRAME_COUNT)),dest)
        report = inspect(dest, job, Path(tmp)/"QA")
        if not report["motion_gate"]:
            raise ValueError("检测到整栏静止或长时间停顿，请复核动作")
        args.output_dir.mkdir()
        (Path(tmp)/"QA").rename(args.output_dir/"QA")
        dest.rename(args.output_dir/dest.name)
    print(args.output_dir/dest.name)


if __name__=="__main__":
    main()
