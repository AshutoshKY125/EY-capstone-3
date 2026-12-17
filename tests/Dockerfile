# Runs unit and contract tests on the same Python version as the services.
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/repo/common:/repo
WORKDIR /repo
COPY common/requirements.txt /tmp/r/common.txt
COPY services/identity/requirements.txt /tmp/r/identity.txt
COPY services/patient/requirements.txt /tmp/r/patient.txt
COPY services/billing/requirements.txt /tmp/r/billing.txt
COPY agents/requirements.txt /tmp/r/agents.txt
RUN pip install --no-cache-dir -r /tmp/r/common.txt -r /tmp/r/identity.txt -r /tmp/r/patient.txt \
    -r /tmp/r/billing.txt -r /tmp/r/agents.txt pytest==8.3.5 ruff==0.11.8
CMD ["sh", "scripts/check.sh"]
