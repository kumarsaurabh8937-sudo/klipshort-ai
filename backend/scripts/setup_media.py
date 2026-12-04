"""Download native Windows FFmpeg and the versioned MediaPipe face model.

Run from the repository root: backend\\venv\\Scripts\\python.exe backend/scripts/setup_media.py
FFmpeg is installed per-project; system PATH and credentials are untouched.
"""
from pathlib import Path
import hashlib
import shutil
import urllib.request
import zipfile
import sys

root = Path(__file__).resolve().parents[2]
(root / 'tmp').mkdir(exist_ok=True)
destination = root / 'tools/ffmpeg'
url = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
archive = root / 'tmp/ffmpeg-essentials.zip'
if sys.platform == 'win32' and not (destination / 'bin/ffmpeg.exe').exists():
    with urllib.request.urlopen(url + '.sha256', timeout=30) as response:
        expected = response.read().decode().split()[0].lower()
    with urllib.request.urlopen(url, timeout=30) as response, archive.open('wb') as output:
        shutil.copyfileobj(response, output)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise RuntimeError('FFmpeg checksum mismatch')
    with zipfile.ZipFile(archive) as package:
        for item in package.infolist():
            parts = Path(item.filename).parts
            if len(parts) < 2 or item.is_dir():
                continue
            target = (destination / Path(*parts[1:])).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise RuntimeError('Unsafe archive path')
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(item) as source, target.open('wb') as output:
                shutil.copyfileobj(source, output)
    print('FFmpeg downloaded, checksum verified, and extracted.')

model = root / 'backend/assets/models/blaze_face_short_range.tflite'
model.parent.mkdir(parents=True, exist_ok=True)
model_url = ('https://storage.googleapis.com/mediapipe-models/face_detector/'
             'blaze_face_short_range/float16/1/blaze_face_short_range.tflite')
if not model.exists():
    with urllib.request.urlopen(model_url, timeout=30) as response, model.open('wb') as output:
        shutil.copyfileobj(response, output)
print('MediaPipe face model ready.')
