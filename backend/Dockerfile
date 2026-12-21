# DocuVault AI backend image.
# Build:  docker build -t docuvault-backend .
# Run:    docker run --env-file .env -p 8000:7860 docuvault-backend
FROM python:3.12-slim

# Hugging Face Spaces runs containers as user 1000, so we do the same everywhere.
RUN useradd --create-home --uid 1000 app
WORKDIR /home/app/backend
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    EMBED_CACHE_DIR=/home/app/models

# Dependencies are copied before the code: Docker caches each step, so editing
# app/*.py later does not reinstall every package.
COPY requirements.txt .
RUN pip install -r requirements.txt

USER app
# Download the embedding model while building, so a fresh server does not
# fetch it from the internet on its first request.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/all-MiniLM-L6-v2', cache_dir='/home/app/models')"
ENV HF_HUB_OFFLINE=1

COPY --chown=app app ./app
COPY --chown=app migrations ./migrations

# Secrets (GEMINI_API_KEY, DATABASE_URL, SUPABASE_*) are given when the container
# starts, never copied into the image. 7860 is the port Hugging Face Spaces expects.
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
