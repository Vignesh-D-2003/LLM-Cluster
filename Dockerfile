FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STUDIO_DATA=/data STUDIO_STATIC=/app/frontend/dist \
    HF_HOME=/data/cache HF_HUB_DISABLE_TELEMETRY=1 \
    DO_NOT_TRACK=1 TOKENIZERS_PARALLELISM=false
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 studio \
    && useradd --uid 10001 --gid studio --create-home studio
WORKDIR /app
COPY server/requirements*.txt ./server/
COPY requirements.txt ./
RUN pip install --no-cache-dir torch==2.16.0 --index-url ${TORCH_INDEX_URL} \
    && pip install --no-cache-dir -r requirements.txt
COPY server/ ./server/
COPY training.py ingestion.py offline.py ./
COPY --from=frontend /build/dist ./frontend/dist
RUN mkdir /data && chown studio:studio /data
USER studio
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "server.api:app", "--host", "0.0.0.0", "--port", "8080", "--no-proxy-headers"]
