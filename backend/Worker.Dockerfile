FROM python:3.12-slim
WORKDIR /app
COPY backend/cloudmatch/__init__.py backend/cloudmatch/worker.py /app/cloudmatch/
ENV CLOUDMATCH_WORKER_PROTOCOL=artifact-v1 PYTHONUNBUFFERED=1
USER 65532:65532
CMD ["python", "-m", "cloudmatch.worker"]
