FROM node:22-bookworm-slim AS frontend-build

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build


FROM ghcr.io/astral-sh/uv:0.12.23-python3.13-trixie-slim AS application

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . ./
COPY --from=frontend-build /frontend/dist ./frontend/dist

EXPOSE 10000
CMD ["sh", "-c", "exec uv run --no-sync uvicorn api:app --host 0.0.0.0 --port ${PORT:-10000}"]
