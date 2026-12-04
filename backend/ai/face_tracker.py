"""Face-tracking 9:16 crop — MediaPipe face detection → FFmpeg crop filter."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def crop_to_vertical(
    input_path: str | Path,
    output_path: str | Path,
    start: float,
    end: float,
) -> Path:
    """
    1. Sample frames with OpenCV + MediaPipe to find average face X position.
    2. Build FFmpeg crop=w:h:x:y for 9:16 (width = height * 9/16).
    3. Re-encode with the crop applied.
    """
    input_path  = Path(input_path)
    output_path = Path(output_path)

    import os
    import cv2
    import mediapipe as mp

    model_path = Path(os.getenv(
        "MEDIAPIPE_FACE_MODEL",
        str(Path(__file__).resolve().parents[1] / "assets/models/blaze_face_short_range.tflite"),
    ))
    if not model_path.is_file():
        raise RuntimeError("MediaPipe face model missing. See docs/LOCAL-SETUP.txt.")
    if end <= start:
        raise ValueError("Crop end must be after start")

    cap = cv2.VideoCapture(str(input_path))
    try:
        if not cap.isOpened():
            raise RuntimeError("Unable to open source video")
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if width < 2 or height < 2:
            raise RuntimeError("Invalid source dimensions")
        face_x_positions = []
        options = mp.tasks.vision.FaceDetectorOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
            min_detection_confidence=0.5,
        )
        with mp.tasks.vision.FaceDetector.create_from_options(options) as detector:
            for sample in range(30):
                cap.set(cv2.CAP_PROP_POS_MSEC, (start + (end - start) * sample / 30) * 1000)
                ok, frame = cap.read()
                if not ok:
                    continue
                image = mp.Image(image_format=mp.ImageFormat.SRGB,
                                 data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                result = detector.detect(image)
                if result.detections:
                    # Follow the largest face rather than averaging different speakers.
                    box = max(result.detections, key=lambda d: d.bounding_box.width * d.bounding_box.height).bounding_box
                    face_x_positions.append(box.origin_x + box.width / 2)
    finally:
        cap.release()

    avg_x = sum(face_x_positions) / len(face_x_positions) if face_x_positions else width / 2
    # Exact 9:16 dimensions fit both landscape and already-vertical sources.
    unit = min(width // 18, height // 32)
    if not unit:
        raise ValueError("Source video is too small for a 9:16 crop")
    crop_w, crop_h = unit * 18, unit * 32
    crop_x = int(max(0, min(avg_x - crop_w / 2, width - crop_w))) // 2 * 2
    crop_y = (height - crop_h) // 4 * 2
    crop_filter = f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y}"

    duration = end - start
    cmd = [
        "ffmpeg",
        "-ss", str(start),
        "-i", str(input_path),
        "-t", str(duration),
        "-vf", crop_filter,
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "aac", "-b:a", "128k",
        "-y", str(output_path),
    ]

    logger.info(f"Face-tracking crop: {crop_filter} | {start:.1f}s – {end:.1f}s")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg crop error: {result.stderr[-400:]}")

    return output_path
