# syntax=docker/dockerfile:1
# TuskAlert worker: Python + CPU-only PyTorch + MegaDetector v5a.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MODEL_PATH=/models/md_v5a.0.0.pt

# OpenCV (a MegaDetector dependency) needs these system libraries.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# CPU-only PyTorch first: the default wheel bundles CUDA and is several GB bigger.
RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the model into the image so a new task never waits on a download.
ADD https://github.com/agentmorris/MegaDetector/releases/download/v5.0/md_v5a.0.0.pt /models/md_v5a.0.0.pt

COPY tuskalert ./tuskalert

RUN useradd --create-home --uid 10001 worker \
 && chmod 644 /models/md_v5a.0.0.pt
USER worker

# No HTTP port: this is a queue worker. ECS restarts it if the process exits.
CMD ["python", "-m", "tuskalert.worker"]
