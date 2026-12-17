FROM node:22-bookworm-slim AS ui
WORKDIR /build
COPY package*.json ./
RUN npm ci
COPY app app
COPY tsconfig.json next.config.mjs ./
RUN STATIC_BUILD=1 NEXT_TELEMETRY_DISABLED=1 npm run build

FROM python:3.11-slim
WORKDIR /app
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py operations.py intelligence.py ./
COPY --from=ui /build/out out
USER 10001
CMD ["sh","-c","exec uvicorn main:site --host 0.0.0.0 --port ${PORT:-8080} --no-access-log"]
