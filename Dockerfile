# =============================================================================
# EVALUATION INTERFACE - DOCKERFILE
# =============================================================================

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --upgrade uv

RUN useradd --create-home --shell /bin/bash appuser

COPY pyproject.toml uv.lock ./
RUN chown -R appuser:appuser /app

USER appuser

RUN uv sync --frozen --no-dev \
    && uv pip install python-multipart

COPY --chown=appuser:appuser src ./src
COPY --chown=appuser:appuser evaluation_interface ./evaluation_interface

EXPOSE 8001

CMD ["uv", "run", "python", "evaluation_interface/app.py"]
