"""Unicode ASS subtitles with an individually highlighted active spoken word."""
from __future__ import annotations
import re
import unicodedata
from pathlib import Path
from services.media_service import run_ffmpeg, assert_av_sync

FONTS_DIR = Path(__file__).resolve().parents[1] / "assets/fonts"


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", str(text))
    text = "".join(c for c in text if not unicodedata.category(c).startswith("C") or c in "\n\t\u200c\u200d")
    return re.sub(r"\s+", " ", text).strip()


def ass_text(text: str) -> str:
    # User-supplied transcript must never become ASS override tags or line breaks.
    return clean_text(text).replace("\\", "＼").replace("{", "｛").replace("}", "｝")


def timestamp(seconds: float) -> str:
    centiseconds = max(0, round(seconds * 100))
    return f"{centiseconds//360000}:{centiseconds//6000%60:02}:{centiseconds//100%60:02}.{centiseconds%100:02}"


def build_ass(words: list[dict], hook_start: float, duration: float, font_size: int = 60) -> str:
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans,{font_size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,2,70,70,220,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    valid = [w for w in sorted(words, key=lambda w: w["start"])
             if clean_text(w["word"]) and w["end"] > hook_start and w["start"] < hook_start + duration]
    groups, group, length = [], [], 0
    for word in valid:
        text = clean_text(word["word"])
        if group and (len(group) >= 5 or length + len(text) > 28
                      or word["start"] - group[-1]["end"] > .8):
            groups.append(group); group = []; length = 0
        group.append({**word, "word": text}); length += len(text) + 1
    if group:
        groups.append(group)
    events = []
    for group in groups:
        for index, word in enumerate(group):
            start = max(0, word["start"] - hook_start)
            next_start = group[index + 1]["start"] - hook_start if index + 1 < len(group) else word["end"] - hook_start
            end = min(duration, max(start + .01, min(next_start, word["end"] - hook_start + .15)))
            if end <= start:
                continue
            line = " ".join((r"{\c&H00D9FF&\b1}" + ass_text(w["word"]) + r"{\c&HFFFFFF&}")
                            if i == index else ass_text(w["word"]) for i, w in enumerate(group))
            events.append(f"Dialogue: 0,{timestamp(start)},{timestamp(end)},Default,,0,0,0,,{line}")
    return header + "\n".join(events) + "\n"


def filter_path(path: Path) -> str:
    return path.resolve().as_posix().replace(":", r"\:").replace("'", r"\'")


def render_captions(input_path: str | Path, output_path: str | Path, words: list[dict],
                    hook_start: float, font_size: int = 60) -> Path:
    from services.media_service import probe
    duration = float(probe(input_path)["format"]["duration"])
    if not words:
        raise ValueError("The selected clip has no timed words for captions.")
    output = Path(output_path)
    subtitles = output.with_suffix(".ass")
    subtitles.write_text(build_ass(words, hook_start, duration, font_size), encoding="utf-8")
    run_ffmpeg(["-i", str(input_path), "-vf",
                f"ass=filename='{filter_path(subtitles)}':fontsdir='{filter_path(FONTS_DIR)}'",
                "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-preset", "fast", "-crf", "22",
                "-c:a", "aac", "-ar", "44100", "-shortest", str(output)])
    assert_av_sync(output)
    return output
