FROM node:24-alpine AS frontend
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci
COPY app ./app
COPY components ./components
COPY lib ./lib
COPY public ./public
COPY next.config.ts tsconfig.json postcss.config.mjs ./
RUN npm run build

FROM python:3.12-slim AS api
WORKDIR /app
COPY backend/requirements.lock /app/requirements.lock
RUN --mount=type=cache,target=/root/.cache/pip pip install -r /app/requirements.lock
COPY backend/pyproject.toml backend/alembic.ini /app/backend/
COPY backend/cloudmatch /app/backend/cloudmatch
COPY backend/migrations /app/backend/migrations
COPY config /app/config
RUN --mount=type=cache,target=/root/.cache/pip pip install --no-deps "./backend"
COPY --from=frontend /app/out /app/web
ENV CLOUDMATCH_CONFIG_DIR=/app/config CLOUDMATCH_WEB_DIR=/app/web
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/cloudmatch
RUN mkdir -p /home/cloudmatch && chown 65532:65532 /home/cloudmatch
USER 65532:65532
CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && exec uvicorn cloudmatch.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --limit-concurrency 16 --no-access-log"]

# Small Render installation: a static frontend and two supervised Python processes.
FROM api AS render
COPY supervisord.conf /app/supervisord.conf
CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && exec supervisord -c /app/supervisord.conf"]
