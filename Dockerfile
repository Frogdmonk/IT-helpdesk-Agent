FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /bin/uv
WORKDIR /srv
ENV UV_COMPILE_BYTECODE=1 PATH="/srv/.venv/bin:$PATH" FASTEMBED_CACHE_PATH=/srv/models
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-default-groups
# Download the embedding model now, so the app starts quickly and works offline.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"
COPY policies ./policies
COPY app ./app
RUN useradd --system app && chown -R app /srv/models
USER app
HEALTHCHECK --interval=5s --timeout=3s --retries=20 --start-period=20s \
  CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
