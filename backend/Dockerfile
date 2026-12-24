# Small, production-style image for the GameLore API.
# Later this image is pushed to Amazon ECR and run on AWS free-tier compute.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install dependencies first so Docker can cache this layer between code changes.
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Bake the embedding model (~66 MB) into the image, so containers start ready and never
# depend on Hugging Face being reachable. Must match the model used to embed the chunks.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ENV EMBEDDING_MODEL=${EMBEDDING_MODEL} \
    MODEL_CACHE_DIR=/opt/models \
    HF_HUB_DISABLE_XET=1
RUN python -c "import os; from fastembed import TextEmbedding; \
TextEmbedding(os.environ['EMBEDDING_MODEL'], cache_dir=os.environ['MODEL_CACHE_DIR'])"
# From here on, never try to download anything at runtime.
ENV HF_HUB_OFFLINE=1

COPY app ./app

# Run as a non-root user (a basic container security practice).
RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
