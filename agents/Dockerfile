# One image for the MCP server, the orchestrator and every agent; START selects the role.
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/srv/common:/srv START=agents.core.server
WORKDIR /srv
COPY common/requirements.txt /tmp/common.txt
COPY agents/requirements.txt /tmp/agents.txt
RUN pip install --no-cache-dir -r /tmp/common.txt -r /tmp/agents.txt && useradd --uid 10001 --no-create-home app
COPY common/common /srv/common/common
COPY agents /srv/agents
COPY data/knowledge /srv/data/knowledge
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["sh", "-c", "if [ \"$RUN_MIGRATIONS\" = true ]; then (cd agents/orchestrator && python -m common.migrate upgrade) || exit 1; fi; exec uvicorn $START:app --host 0.0.0.0 --port 8000 --no-access-log"]
