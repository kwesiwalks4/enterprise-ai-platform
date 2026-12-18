FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/home/app/.cache/huggingface

WORKDIR /app

# CPU-only PyTorch first: the default PyPI wheel bundles CUDA and adds
# several GB to the image. sentence-transformers then reuses this torch.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch

COPY requirements.txt .
RUN pip install -r requirements.txt

# Run as a non-root user; uploads and the model cache must be writable by it.
RUN useradd --create-home --uid 1000 app \
 && mkdir -p /app/uploads /home/app/.cache/huggingface \
 && chown -R app:app /app /home/app/.cache
COPY --chown=app:app . .
USER app

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# Apply migrations, then serve. Dev hot-reload lives in docker-compose.override.yml.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers"]
