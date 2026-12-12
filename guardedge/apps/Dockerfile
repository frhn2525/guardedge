# Satu image multi-arch (amd64 + arm64) untuk semua komponen GuardEdge.
# Komponen dipilih lewat command: python -m guardedge.<fusion|camera|ai|alarm|notifier|monitor|sim>
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY ai/model/yolov8n.onnx /app/model/yolov8n.onnx
COPY guardedge /app/guardedge
ARG APP_VERSION=v1
ENV APP_VERSION=${APP_VERSION}
CMD ["python", "-m", "guardedge.fusion"]
