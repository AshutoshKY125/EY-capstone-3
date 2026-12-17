# Build from the repository root: docker build -f services/billing/Dockerfile .
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/srv/common SEED_DIR=/srv/seed
WORKDIR /srv/service
COPY common/requirements.txt /tmp/common.txt
RUN pip install --no-cache-dir -r /tmp/common.txt
COPY services/billing/requirements.txt /tmp/service.txt
RUN pip install --no-cache-dir -r /tmp/service.txt && useradd --uid 10001 --no-create-home app
COPY common/common /srv/common/common
COPY data/seed /srv/seed
COPY services/billing/ /srv/service/
RUN mkdir -p /data/documents && chown app /data/documents
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=5 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["python", "-m", "common.start"]
