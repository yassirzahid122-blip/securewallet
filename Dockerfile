# Development image, used by docker compose. A smaller production image comes in Phase 4.
FROM python:3.12-slim

# uv binary, copied from its official image.
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /bin/

WORKDIR /code

# Install dependencies first, so this layer is cached until pyproject.toml or uv.lock change.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

COPY . .

ENV PATH="/code/.venv/bin:$PATH"
EXPOSE 8000

# --reload restarts the server when files in the mounted app/ folder change.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
