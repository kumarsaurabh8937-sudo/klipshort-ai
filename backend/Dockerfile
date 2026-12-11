FROM python:3.14-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    ffmpeg \
    fonts-noto-core \
    git \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    wget \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .

# Pre-install pip build tools to prevent 'getting requirements to build wheel' errors
RUN pip install --no-cache-dir --upgrade pip setuptools wheel setuptools-rust

# Install PyTorch CPU first (keeps image small, prevents Render OOM)
RUN pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu

# Install the rest of the dependencies
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /tmp/klipshort-ai

ENV MEDIAPIPE_FACE_MODEL=/opt/mediapipe/blaze_face_short_range.tflite
RUN mkdir -p /opt/mediapipe && wget -q -O /opt/mediapipe/blaze_face_short_range.tflite \
    https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite

# Cache the verified CPU default at the exact location used by the worker.
RUN python -c "from ai.transcriber import get_model; get_model()"

CMD ["sh", "/app/start-service.sh"]
