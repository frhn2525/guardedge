# Website presentasi GuardEdge 3D: Python stdlib + file statis (three.js disertakan, tanpa CDN)
FROM python:3.12-slim
WORKDIR /app
COPY server.py ./
COPY static ./static
ENV PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
USER nobody
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=2)"
CMD ["python", "server.py"]
