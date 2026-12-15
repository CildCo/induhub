ARG REGISTRY=docker.io
FROM ${REGISTRY}/library/python:3.12-slim
WORKDIR /app
COPY backend/pyproject.toml backend/alembic.ini ./
COPY backend/src ./src
COPY backend/migrations ./migrations
COPY scripts ./scripts
RUN pip install --no-cache-dir .
CMD ["uvicorn", "induhub.main:app", "--host", "0.0.0.0", "--port", "8000"]
