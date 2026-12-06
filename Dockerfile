# ---- 1. Build the React frontend -------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Python API + OCR runtime ---------------------------------------------
FROM python:3.13-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-guj libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

# Bundle the models so the container needs no downloads at runtime:
#   * Whisper base (CTranslate2 int8, ~145 MB) for speech-to-text
#   * YuNet face detector (OpenCV Zoo, MIT licence, ~230 KB) for face blurring
RUN python -c "from faster_whisper import download_model; download_model('base', output_dir='/app/models/whisper-base')"
ADD https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx /app/models/face_detection_yunet_2023mar.onnx
RUN python -c "import cv2; cv2.FaceDetectorYN.create('/app/models/face_detection_yunet_2023mar.onnx', '', (320, 320)); print('face model ok')" \
 && chmod -R a+rX /app/models
ENV ENABLE_WHISPER=true WHISPER_MODEL=/app/models/whisper-base FACE_MODEL=/app/models/face_detection_yunet_2023mar.onnx \
    HF_HUB_OFFLINE=1
COPY backend/ backend/
COPY samples/ samples/
COPY --from=web /web/dist frontend/dist

# Run as an unprivileged user.
RUN useradd --create-home --uid 10001 documind && mkdir -p backend/data && chown -R documind backend/data
USER documind
WORKDIR /app/backend
ENV PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health')"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
