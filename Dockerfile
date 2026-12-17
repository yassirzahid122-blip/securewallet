# Production image. Two stages: the first installs dependencies with uv, the second
# copies only the finished virtual environment and the code. uv, its cache and build
# files never reach the image that runs.
#   docker build -t securewallet .
# (The dev stack in docker-compose.yml uses Dockerfile.dev, with hot reload.)

# ---- Stage 1: build the virtual environment --------------------------------------
FROM python:3.12-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.13.16 /uv /bin/uv

# Compile .pyc files now, so the first requests don't pay for it. Copy files out of
# uv's cache instead of linking, since the cache stays behind in this stage.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /code
COPY pyproject.toml uv.lock ./
# --no-dev leaves out pytest, mypy, Ruff and the rest: less code to attack and to ship.
RUN uv sync --frozen --no-dev --no-install-project

# ---- Stage 2: the image that runs -------------------------------------------------
FROM python:3.12-slim

# A user with no password, no shell login and no home: if someone breaks into the app,
# they are not root in the container and can't change the code or install anything.
# uid 1000 because Hugging Face Spaces runs every container as uid 1000 anyway.
RUN groupadd --system --gid 1000 app \
    && useradd --system --uid 1000 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /code
# Owned by root, so the app user can read the code but not change it.
COPY --from=build /code/.venv /code/.venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

ENV PATH="/code/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production

USER app
EXPOSE 8000

# Hosts send health checks here. Python's own urllib, so the image needs no curl.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=4)"]

# Migrate, then serve. No --reload. Most hosts choose the port with $PORT, and Uvicorn
# reads WEB_CONCURRENCY for the number of worker processes (default 1).
# --no-proxy-headers: the app reads the client IP itself (app/security/client_ip.py,
# TRUSTED_PROXY_HOPS), counting from the right of X-Forwarded-For. Uvicorn told to trust
# every proxy would take the leftmost entry instead, which any client can forge.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers --no-access-log"]
