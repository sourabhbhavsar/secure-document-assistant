# Used by the worker service in docker-compose.yml.
FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY app ./app
RUN useradd --system worker
USER worker
CMD [".venv/bin/python", "-m", "app.worker.main"]
