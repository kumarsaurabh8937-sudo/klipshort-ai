"""Fast launcher preflight. Never prints environment values or credentials."""
import importlib.util
from pathlib import Path
import shutil
import sys
from urllib.parse import urlparse
import os

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))
from config import load_environment

load_environment()
errors = []
for name in ("fastapi", "uvicorn", "celery", "redis", "firebase_admin", "boto3", "whisper", "mediapipe", "cv2"):
    if importlib.util.find_spec(name) is None:
        errors.append(f"Missing Python module: {name}")
for command in ("ffmpeg", "ffprobe", "node", "npm.cmd"):
    if not shutil.which(command):
        errors.append(f"Missing command: {command}")
for path in (backend / ".env", backend.parent / "frontend/.env.local",
             backend / "assets/models/blaze_face_short_range.tflite"):
    if not path.is_file():
        errors.append(f"Missing local file: {path.relative_to(backend.parent)}")
redis_url = urlparse(os.getenv("REDIS_URL", ""))
if redis_url.hostname not in ("localhost", "127.0.0.1") or redis_url.port != 6380 or redis_url.path != "/0":
    errors.append("The launcher requires Redis on localhost, port 6380, database 0.")
try:
    from utils.firebase_auth import _init_firebase
    _init_firebase()
except Exception:
    errors.append("Firebase Admin could not initialize. Check the existing local credential configuration.")
if errors:
    for error in errors:
        print("[ERROR] " + error)
    sys.exit(1)
print("[OK] Python modules, local configuration, FFmpeg, face model and Node are ready.")
