"""Bounded-memory media inspection and strict FFmpeg execution."""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path


class MediaValidationError(ValueError):
    pass


def run_ffmpeg(arguments: list[str], timeout: int = 1800) -> None:
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *arguments],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )
    if result.returncode:
        # Commands only receive local paths; never include cloud URLs or credentials.
        raise RuntimeError("FFmpeg: " + result.stderr.strip()[-800:])


def probe(path: str | Path, count_packets: bool = False) -> dict:
    command = ["ffprobe", "-v", "error"]
    if count_packets:
        command += ["-count_packets"]
    command += ["-show_streams", "-show_format", "-of", "json", str(path)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=600)
        if result.returncode or result.stderr.strip():
            raise MediaValidationError("The video is incomplete or corrupt. Upload a fully downloaded file.")
        return json.loads(result.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        raise MediaValidationError("Unable to read the complete video. Try a shorter, valid file.") from exc


def stream_duration(stream: dict) -> float:
    try:
        value = float(stream.get("duration", 0))
        if not value and stream.get("duration_ts") and stream.get("time_base"):
            numerator, denominator = map(int, stream["time_base"].split("/"))
            value = int(stream["duration_ts"]) * numerator / denominator
        return value if math.isfinite(value) else 0
    except (ValueError, TypeError, ZeroDivisionError):
        return 0


def validate_source(path: str | Path) -> dict:
    """Read every packet, then decode every frame to detect truncated/corrupt payloads.

    ffprobe's small per-stream summary avoids accumulating packet JSON in RAM.
    FFmpeg -xerror also catches damaged frame payloads that still demux successfully.
    """
    data = probe(path, count_packets=True)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float(data.get("format", {}).get("duration", 0))
        valid = (video and audio and video.get("width", 0) > 0 and video.get("height", 0) > 0
                 and int(video.get("nb_read_packets", 0)) > 0
                 and int(audio.get("nb_read_packets", 0)) > 0
                 and math.isfinite(duration) and duration > 0)
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise MediaValidationError("Upload a complete video with non-empty video and audio tracks.")
    try:
        run_ffmpeg(["-xerror", "-err_detect", "explode", "-i", str(path),
                    "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"], timeout=1800)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        raise MediaValidationError("The video is incomplete or corrupt. Finish downloading it before uploading.") from exc
    return {"duration": duration, "width": video["width"], "height": video["height"]}


def assert_av_sync(path: str | Path, tolerance: float = 0.15,
                   expected_duration: float | None = None) -> dict:
    data = probe(path)
    videos = [s for s in data.get("streams", []) if s.get("codec_type") == "video"]
    audios = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    if not videos or not audios:
        raise RuntimeError("Output must contain video and audio.")
    vdur, adur = stream_duration(videos[0]), stream_duration(audios[0])
    if min(vdur, adur) <= 0 or abs(vdur - adur) > tolerance:
        raise RuntimeError(f"Audio/video sync failed: video {vdur:.3f}s, audio {adur:.3f}s.")
    if expected_duration is not None and abs(vdur - expected_duration) > tolerance:
        raise RuntimeError(f"Output duration {vdur:.3f}s differs from selected {expected_duration:.3f}s.")
    return {"duration": vdur, "audio_duration": adur,
            "width": videos[0]["width"], "height": videos[0]["height"]}
