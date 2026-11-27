#!/usr/bin/env bash
# Send N requests through the ingress and count which backend version answered.
#   scripts/verify-split.sh [requests] [base-url]
# Example: scripts/canary.sh 10 && scripts/verify-split.sh 200
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require curl

n="${1:-100}"
url="${2:-http://localhost:${INGRESS_HOST_PORT}}"
if ! [[ "$n" =~ ^[0-9]+$ ]] || ((n == 0)); then
  die "Request count must be a positive number"
fi

v1=0 v2=0 other=0 errors=0
for ((i = 1; i <= n; i++)); do
  body="$(curl -s -m 10 -w '\n%{http_code}' "${url}/api/info" || true)"
  code="${body##*$'\n'}"
  if [[ "$code" != "200" ]]; then
    errors=$((errors + 1))
    continue
  fi
  case "$body" in
    *'"backend_version":"v1"'* | *'"backend_version": "v1"'*) v1=$((v1 + 1)) ;;
    *'"backend_version":"v2"'* | *'"backend_version": "v2"'*) v2=$((v2 + 1)) ;;
    *) other=$((other + 1)) ;;
  esac
done

pct() { awk -v a="$1" -v b="$n" 'BEGIN { printf "%.1f", (a * 100) / b }'; }
printf '\nRequests: %d to %s/api/info\n' "$n" "$url"
printf '  backend v1 : %4d  (%s%%)\n' "$v1" "$(pct "$v1")"
printf '  backend v2 : %4d  (%s%%)\n' "$v2" "$(pct "$v2")"
printf '  other      : %4d\n' "$other"
printf '  errors     : %4d  (%s%%)\n' "$errors" "$(pct "$errors")"
