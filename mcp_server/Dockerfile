FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /bin/uv
WORKDIR /srv
ENV UV_COMPILE_BYTECODE=1 PATH="/srv/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --only-group mcp
COPY mcp_server ./mcp_server
RUN useradd --system app
USER app
CMD ["uvicorn", "mcp_server.server:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001"]
