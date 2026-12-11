"""Dynamic zoom — zooms in on high-energy keyword moments via FFmpeg zoompan."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from ai.hook_extractor import HIGH_ENERGY_WORDS, clean_word
from services.media_service import assert_av_sync

logger = logging.getLogger(__name__)


def apply_zoom(
    input_path: str | Path,
    output_path: str | Path,
    words: list[dict],
    hook_start: float,
    zoom_factor: float = 1.15,
    fps: int = 30,
    preserve_edges: bool = False,
) -> Path:
    """
    Applies smooth zoom-in / zoom-out on high-energy words using FFmpeg zoompan filter.
    """
    input_path  = Path(input_path)
    output_path = Path(output_path)

    # Find keyword timestamps (relative to hook start)
    zoom_moments: list[tuple[float, float]] = []
    for w in words:
        clean = clean_word(w["word"])
        if clean in HIGH_ENERGY_WORDS:
            rel_start = max(0.0, w["start"] - hook_start)
            rel_end   = max(0.0, w["end"]   - hook_start)
            zoom_moments.append((rel_start, rel_end))

    if preserve_edges:
        zoom_filter = "null"
    elif not zoom_moments:
        # No keywords — gentle constant zoom
        zoom_filter = f"fps={fps},zoompan=z='1.05':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps={fps}"
    else:
        # Build zoompan expression that zooms in during keyword windows
        parts = []
        for start_s, end_s in zoom_moments:
            start_f = int(start_s * fps)
            end_f   = int(end_s   * fps)
            parts.append(
                f"between(on,{start_f},{end_f})"
            )
        zoom_expr = "+".join(parts) if parts else "1"
        # Clamp to [1, zoom_factor]
        zoom_expr = f"if(gt({zoom_expr},0),{zoom_factor},1)"
        zoom_filter = (
            f"fps={fps},zoompan=z='{zoom_expr}'"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps={fps}"
        )

    cmd = [
        "ffmpeg", "-i", str(input_path),
        "-vf", zoom_filter,
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "aac", "-ar", "44100", "-shortest",
        "-y", str(output_path),
    ]

    logger.info(f"Applying zoom on {len(zoom_moments)} keyword moments")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Keyword zoom failed: {result.stderr[-400:]}")
    assert_av_sync(output_path)

    return output_path
