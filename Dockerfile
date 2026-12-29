# 前端构建
FROM node:24-slim AS web
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 运行镜像
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DB_PATH=/data/smartdesk.db DEMO_DATA_DIR=/app/demo-data STATIC_DIR=/app/static
WORKDIR /app/backend
COPY backend/requirements.lock ./
RUN pip install --no-cache-dir --disable-pip-version-check --require-hashes -r requirements.lock
COPY backend/app ./app
COPY demo-data /app/demo-data
COPY --from=web /src/dist /app/static
RUN useradd --system --uid 10001 smartdesk && mkdir /data && chown smartdesk /data
USER smartdesk
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "warning"]
