"""Smoothed face-follow crop, or a full-fit layout for slides and charts."""
from __future__ import annotations
import os
from pathlib import Path
from services.media_service import run_ffmpeg, assert_av_sync

CHART_FILTER = (
    "[0:v]setpts=PTS-STARTPTS,split=2[back][front];"
    "[back]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[bg];"
    "[front]scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2[fg];"
    "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30[v]"
)


def smooth_centers(samples: list[tuple[float, float]], width: int) -> list[tuple[float, float]]:
    result = []
    for time, center in samples:
        if result:
            dt = max(.001, time - result[-1][0])
            # Exponential easing and a maximum pan speed suppress detection jitter.
            alpha = 1 - 2 ** (-dt / .6)
            change = (center - result[-1][1]) * alpha
            center = result[-1][1] + max(-width * .25 * dt, min(width * .25 * dt, change))
        result.append((time, center))
    return result


def pan_expression(samples: list[tuple[float, float]], width: int, crop_width: int) -> str:
    points = [(t, max(0, min(x - crop_width / 2, width - crop_width))) for t, x in samples]
    if len(points) == 1:
        return str(round(points[0][1], 2))
    terms = [f"lt(t,{points[0][0]:.3f})*{points[0][1]:.3f}"]
    for (t0, x0), (t1, x1) in zip(points, points[1:]):
        terms.append(f"gte(t,{t0:.3f})*lt(t,{t1:.3f})*({x0:.3f}+(t-{t0:.3f})*{(x1-x0)/(t1-t0):.5f})")
    terms.append(f"gte(t,{points[-1][0]:.3f})*{points[-1][1]:.3f}")
    return "+".join(terms)


def detect_faces(input_path: Path, start: float, end: float) -> tuple[int, int, list]:
    import cv2
    import mediapipe as mp
    model = Path(os.getenv("MEDIAPIPE_FACE_MODEL", str(Path(__file__).resolve().parents[1] / "assets/models/blaze_face_short_range.tflite")))
    if not model.is_file():
        raise RuntimeError("MediaPipe face model missing. Run backend/scripts/setup_media.py.")
    cap = cv2.VideoCapture(str(input_path))
    try:
        if not cap.isOpened():
            raise RuntimeError("Unable to open source video")
        width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        samples = []
        options = mp.tasks.vision.FaceDetectorOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model)), min_detection_confidence=.5)
        with mp.tasks.vision.FaceDetector.create_from_options(options) as detector:
            count = max(2, min(120, int((end - start) * 2)))
            for index in range(count):
                time = (end - start) * index / count
                cap.set(cv2.CAP_PROP_POS_MSEC, (start + time) * 1000)
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError("Unreadable frame during face tracking")
                result = detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB,
                    data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
                if result.detections:
                    box = max(result.detections, key=lambda d: d.bounding_box.width * d.bounding_box.height).bounding_box
                    samples.append((time, box.origin_x + box.width / 2))
        return width, height, samples
    finally:
        cap.release()


def crop_to_vertical(input_path: str | Path, output_path: str | Path, start: float, end: float,
                     layout_info: dict | None = None) -> Path:
    if end <= start:
        raise ValueError("Crop end must be after start")
    width, height, samples = detect_faces(Path(input_path), start, end)
    if min(width, height) < 32:
        raise ValueError("Source video is too small")
    chart_safe = not samples
    if chart_safe:
        filters = CHART_FILTER
    else:
        unit = min(width // 18, height // 32)
        crop_w, crop_h = unit * 18, unit * 32
        pan = pan_expression(smooth_centers(samples, width), width, crop_w)
        filters = (f"[0:v]setpts=PTS-STARTPTS,crop={crop_w}:{crop_h}:x='{pan}':y={(height-crop_h)//4*2},"
                   "scale=1080:1920,setsar=1,fps=30[v]")
    run_ffmpeg(["-ss", str(start), "-i", str(input_path), "-t", str(end-start),
                "-filter_complex", filters, "-map", "[v]", "-map", "0:a:0",
                "-af", "aresample=async=1:first_pts=0", "-c:v", "libx264", "-preset", "fast",
                "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100",
                "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(output_path)])
    assert_av_sync(output_path, expected_duration=end-start)
    if layout_info is not None:
        layout_info.update(chart_safe=chart_safe, layout="full_fit" if chart_safe else "face_follow")
    return Path(output_path)
