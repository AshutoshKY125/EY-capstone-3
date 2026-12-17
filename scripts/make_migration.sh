#!/bin/sh
# Generates the first migration of each named service against its empty database.
set -eu
for s in "$@"; do
  name="$(echo "$s" | tr _ -)-service"
  MSYS_NO_PATHCONV=1 docker compose run --rm --no-deps -T --user root \
    -v "$(pwd -W 2>/dev/null || pwd)/services/$s/migrations:/srv/service/migrations" \
    "$name" python -m common.migrate revision initial 0001
  f="$(ls services/$s/migrations/versions/0001*.py)"
  python - "$f" <<'PY'
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8").read()
s = s.replace("from alembic import op\n", "from alembic import op\nfrom common.db import AUDIT_TRIGGER\n", 1)
s = s.replace("\n\ndef downgrade()", "    op.execute(AUDIT_TRIGGER)\n\n\ndef downgrade()", 1).replace("\n\n    op.execute(AUDIT", "\n    op.execute(AUDIT")
open(p, "w", encoding="utf-8", newline="\n").write(s)
PY
done
