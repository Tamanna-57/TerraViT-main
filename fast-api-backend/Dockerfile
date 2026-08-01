FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# system deps some torch/Pillow wheels want
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

# CPU-only torch, installed first from the PyTorch CPU index. The default PyPI
# wheels pull several GB of CUDA libraries that are dead weight on Render.
# requirements.txt also pins torch==2.3.1; per PEP 440 that specifier matches
# the already-installed 2.3.1+cpu local version, so the second pip call treats
# it as satisfied and does not replace it with the CUDA build.
RUN pip install --index-url https://download.pytorch.org/whl/cpu \
        torch==2.3.1 torchvision==0.18.1 \
 && pip install -r requirements.txt

COPY . .

# Checkpoint lives outside the image (it is gitignored and ~348 MiB). It is
# downloaded on first use — see weights.py. Mount a Render disk here to persist
# it across restarts and skip the re-download on every cold start.
ENV TERRAVIT_WEIGHTS_PATH=/app/weights/SatViT_V2.pt
RUN mkdir -p /app/weights

# Render injects PORT; the default keeps `docker run` working locally.
ENV PORT=8000
EXPOSE 8000

# Single worker is deliberate: each uvicorn worker loads its own copy of the
# model, so 2 workers would roughly double RSS and OOM a 2 GB instance.
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
