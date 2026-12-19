#!/usr/bin/env bash
# Start the vendor doubles, run the suite against $KEEP_URL, print a scorecard.
# Arguments pass through to the suite: ./run.sh --area GW-CHAT --case HTTP-001 -v
# Exit status is the suite's: 0 only when every selected case passed. 2 means the doubles
# did not start. README.md lists the settings.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here"

export KEEP_URL="${KEEP_URL:-http://127.0.0.1:8080}"
port="${KEEP_URL##*:}"
port="${port%%/*}"
case "$port" in '' | *[!0-9]*) port=80 ;; esac
mgmt="${KEEP_MGMT_URL:-http://console.localhost:$port}"
app="${KEEP_APP_URL:-http://fixture.localhost:$port}"

bind="${DOUBLE_BIND:-127.0.0.1}"
openai_port="${DOUBLE_OPENAI_PORT:-19201}"
anthropic_port="${DOUBLE_ANTHROPIC_PORT:-19202}"
oidc_port="${DOUBLE_OIDC_PORT:-19090}"
export DOUBLE_OPENAI_URL="${DOUBLE_OPENAI_URL:-http://127.0.0.1:$openai_port}"
export DOUBLE_ANTHROPIC_URL="${DOUBLE_ANTHROPIC_URL:-http://127.0.0.1:$anthropic_port}"
out="${CONFORMANCE_OUT:-$here/out/scorecard.json}"
export PYTHONDONTWRITEBYTECODE=1

doubles=(--host "$bind" --openai-port "$openai_port" --anthropic-port "$anthropic_port")
if [ "${DOUBLE_OIDC:-start}" = "external" ]; then
  doubles+=(--no-oidc)
else
  doubles+=(--oidc-port "$oidc_port"
    --client-id "${OIDC_CLIENT_ID:-middleware-local}"
    --client-secret "${OIDC_CLIENT_SECRET:-local-fixture-secret}"
    --redirect-uri "${mgmt%/}/auth/callback"
    --redirect-uri "${app%/}/_mw/auth/callback"
    --subject "${KEEP_OPERATOR_SUBJECT:-operator-1}"
    --subject "${KEEP_USER_SUBJECT:-user-1}"
    --subject "${KEEP_OTHER_USER_SUBJECT:-user-2}")
  if [ -n "${DOUBLE_OIDC_ISSUER:-}" ]; then
    doubles+=(--issuer "$DOUBLE_OIDC_ISSUER")
  fi
fi

log="$(mktemp "${TMPDIR:-/tmp}/conformance-doubles.XXXXXX")"
pid=""
cleanup() {
  if [ -n "$pid" ]; then
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  fi
  rm -f "$log"
}
trap cleanup EXIT INT TERM

python3 -m doubles "${doubles[@]}" >"$log" 2>&1 &
pid=$!
for _ in $(seq 100); do
  if grep -q '^ready$' "$log" || ! kill -0 "$pid" 2>/dev/null; then
    break
  fi
  sleep 0.1
done
if ! grep -q '^ready$' "$log"; then
  echo "run.sh: the doubles did not start:" >&2
  cat "$log" >&2
  exit 2
fi
cat "$log"

status=0
python3 -m suite --out "$out" "$@" || status=$?
exit "$status"
