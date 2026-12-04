# Versioned Python runtime; the Python dependency graph is locked in uv.lock.
FROM python:3.11.9-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Pin the build tool so dependency resolution is reproducible.
RUN python -m pip install --no-cache-dir uv==0.10.0

# Copy source before syncing so uv can install the project itself.
COPY pyproject.toml uv.lock ./
COPY src/ ./src/

# --locked fails rather than silently rewriting uv.lock.
RUN uv sync --locked --no-dev --no-cache

ENV PATH="/app/.venv/bin:${PATH}"

# The agent reads newline-delimited market events from stdin and writes
# newline-delimited actions to stdout.
CMD ["python", "-m", "market_maker.main"]
