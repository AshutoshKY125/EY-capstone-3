#!/usr/bin/env bash
# Releases one image tag: migrations, new revisions, smoke test, and rollback when anything fails.
#   GROUP=Azure PREFIX=ashu-capstone3 ACR=acrashucapstone3 scripts/release.sh <tag>
set -euo pipefail
TAG="$1"
SERVICES="identity patient doctor-staff appointment emr lab pharmacy billing bed-ward notification"
AGENTS="agents mcp concierge triage clinical-docs lab-results pharmacy-safety billing-insurance operations"
declare -A PREVIOUS

image_of() { # every agent app runs the shared "agents" image
  case " $AGENTS " in *" $1 "*) echo agents ;; *) echo "$1" ;; esac
}

rollback() {
  echo "::error::Release failed. Restoring the previous images."
  for app in "${!PREVIOUS[@]}"; do
    az containerapp update -g "$GROUP" -n "$PREFIX-$app" --image "${PREVIOUS[$app]}" -o none || true
  done
  exit 1
}
trap rollback ERR

run_job() {
  local name="$PREFIX-mig-$1" run status
  az containerapp job update -g "$GROUP" -n "$name" --image "$ACR.azurecr.io/$(image_of "$1"):$TAG" -o none
  run="$(az containerapp job start -g "$GROUP" -n "$name" --query name -o tsv)"
  for _ in $(seq 60); do
    status="$(az containerapp job execution show -g "$GROUP" -n "$name" --job-execution-name "$run" --query properties.status -o tsv)"
    [ "$status" = Succeeded ] && return 0
    [ "$status" = Failed ] && return 1
    sleep 5
  done
  return 1
}

for database in $SERVICES agents; do run_job "$database"; done

for app in $SERVICES $AGENTS gateway web; do
  PREVIOUS[$app]="$(az containerapp show -g "$GROUP" -n "$PREFIX-$app" --query 'properties.template.containers[0].image' -o tsv)"
  az containerapp update -g "$GROUP" -n "$PREFIX-$app" --image "$ACR.azurecr.io/$(image_of "$app"):$TAG" -o none
done

url="https://$(az containerapp show -g "$GROUP" -n "$PREFIX-gateway" --query properties.configuration.ingress.fqdn -o tsv)"
web="https://$(az containerapp show -g "$GROUP" -n "$PREFIX-web" --query properties.configuration.ingress.fqdn -o tsv)"
for _ in $(seq 30); do
  if curl -fsS "$url/ready" >/dev/null && curl -fsS "$web/healthz" >/dev/null; then ready=1; break; fi
  sleep 10
done
[ "${ready:-}" = 1 ]
[ "$(curl -s -o /dev/null -w '%{http_code}' "$url/v1/patients")" = 401 ] # protected without a token
echo "Released $TAG"
