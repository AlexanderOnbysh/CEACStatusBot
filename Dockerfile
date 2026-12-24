FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY captcha.onnx ./
COPY CEACStatusBot ./CEACStatusBot

# State (status history + failure counter) lives on a volume.
ENV STATE_FILE=/data/status_record.json
# Same UID as the rest of the homelab, so /data and the Docker secret files are readable.
USER 1000:1000
CMD ["python", "-m", "CEACStatusBot"]
