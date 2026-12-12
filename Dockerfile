FROM node:24-bookworm AS webbuild
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app

RUN useradd --create-home --uid 1000 --shell /usr/sbin/nologin app

COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY backend /app/backend
COPY sandbox /app/sandbox
COPY evals /app/evals
COPY docs /app/docs
COPY --from=webbuild /src/frontend/dist /app/frontend/dist
COPY --from=webbuild /usr/share/zoneinfo /usr/share/zoneinfo

# App sqlite, the sandbox db (created from seed.sql on boot), and learned cases.
RUN mkdir -p /app/data /app/sandbox/data /app/evals/cases/auto \
    && chown -R app:app /app/data /app/sandbox/data /app/evals/cases/auto

ENV PYTHONPATH=/app/backend
ENV LLM_MODE=mock
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
USER app
EXPOSE 8000
# Render injects PORT. Local runs keep 8000. exec so uvicorn is pid 1.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
