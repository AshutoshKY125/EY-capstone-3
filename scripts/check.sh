#!/bin/sh
# Lint, unit tests and contract tests. Run with:
#   docker build -t ashu-smarthospital-tests -f tests/Dockerfile . && docker run --rm -v .:/repo ashu-smarthospital-tests
set -eu
export PATIENT_REF_HMAC_KEY=test-key
ruff check --no-cache common services gateway agents infra tests data scripts
for dir in common agents/guardrails services/*; do
  if ls "$dir"/tests/test_*.py >/dev/null 2>&1; then
    echo "== $dir"
    (cd "$dir" && SERVICE_NAME="$(basename "$dir")-service" python -m pytest -q -p no:cacheprovider tests)
  fi
done
python scripts/export_contracts.py --check
