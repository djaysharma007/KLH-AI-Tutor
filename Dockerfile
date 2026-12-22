FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models/hf \
    SENTENCE_TRANSFORMERS_HOME=/models/sentence_transformers

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    ffmpeg \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install Piper standalone binary (fast, zero Python phonemizer wheel issues)
ARG PIPER_VERSION=2023.11.14-2
RUN mkdir -p /opt/piper \
    && curl -fsSL "https://github.com/rhasspy/piper/releases/download/${PIPER_VERSION}/piper_linux_x86_64.tar.gz" \
    | tar -xz -C /opt/ \
    && ln -sf /opt/piper/piper /usr/local/bin/piper \
    || echo "Warning: Piper binary download failed; will retry or rely on edge-tts"

# Install CPU-only PyTorch first to keep image lean
RUN pip install --no-cache-dir torch==2.5.1+cpu --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app
COPY scripts /app/scripts
COPY courses /app/courses
COPY prompts /app/prompts

RUN mkdir -p /media/audio /media/lessons /media/uploads /models/piper /models/hf /models/sentence_transformers

EXPOSE 8000
CMD ["uvicorn", "app.gateway.main:app", "--host", "0.0.0.0", "--port", "8000"]
