FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TIKTOKEN_CACHE_DIR=/srv/token-cache PATH="/srv/backend/.venv/bin:$PATH"
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev && python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"
COPY backend/app ./app
COPY backend/scripts ./scripts
COPY data/snapshots /srv/data/snapshots
RUN useradd --uid 10001 -m reviewer && mkdir -p /srv/history && chown reviewer /srv/history
ENV REPOXRAY_DB=/srv/history/runs.sqlite
USER reviewer
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
