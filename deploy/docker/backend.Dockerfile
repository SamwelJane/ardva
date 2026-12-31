# API and workers. Build from the repository root:
#   docker build -f deploy/docker/backend.Dockerfile -t ardva/api:<version> .
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ARDVA_SQL_DIR=/app/db/sql
# Tesseract reads scanned pages of paper logbooks (the worker); its version is recorded with every page.
# DejaVu Sans is embedded in every PDF, as PDF/A requires.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 10001 --home /app ardva
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# Security updates published since the base image was built.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./
COPY db/sql ./db/sql
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
# WEB_CONCURRENCY sets the number of processes (one uses about one core). A process busy with sign-ins is not dead:
# wait 30 s, not 5, before it is replaced.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--timeout-worker-healthcheck", "30", "--proxy-headers", "--forwarded-allow-ips=*"]
