FROM node:24-bookworm-slim AS ocr
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts --include=optional

FROM python:3.13-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY --from=ocr /usr/local/bin/node /usr/local/bin/node
COPY --from=ocr /app/frontend/node_modules frontend/node_modules
COPY frontend/ocr.mjs frontend/
COPY frontend/public/compat.js frontend/public/
COPY frontend/local frontend/local
COPY backend/*.py backend/
USER 10001
CMD ["sh", "-c", "exec python -m uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
