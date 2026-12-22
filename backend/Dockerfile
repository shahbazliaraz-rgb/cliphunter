# ClipHunter backend (API + worker share this image)
FROM ubuntu:24.04

ARG GPU=0
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 DATA_DIR=/data MODELS_DIR=/app/models PATH=/opt/venv/bin:$PATH

# Python 3.12, ffmpeg (+ VAAPI/QSV drivers; NVENC is loaded from the host driver), espeak-ng for the
# demo stream, GL/EGL for MediaPipe, fonts for burned-in captions and thumbnails (Latin + Cyrillic)
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-venv ca-certificates curl ffmpeg espeak-ng libegl1 libgles2 libgl1 libglib2.0-0 \
      fonts-inter fonts-dejavu-core fonts-noto-core fontconfig \
    && rm -rf /var/lib/apt/lists/* && fc-cache -f && python3 -m venv /opt/venv

WORKDIR /app
COPY requirements.txt requirements-dev.txt requirements-gpu.txt ./
RUN pip install -r requirements-dev.txt && if [ "$GPU" = "1" ]; then pip install -r requirements-gpu.txt; fi

COPY models ./models
COPY app ./app
COPY tests ./tests
COPY pytest.ini ./

# GPU builds: make the pip-installed CUDA libraries visible to CTranslate2 (faster-whisper)
ENV LD_LIBRARY_PATH=/opt/venv/lib/python3.12/site-packages/nvidia/cublas/lib:/opt/venv/lib/python3.12/site-packages/nvidia/cudnn/lib

VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s CMD curl -fsS http://localhost:8000/api/health || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
