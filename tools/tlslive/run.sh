#!/usr/bin/env bash
# Runs crates/tlslink against the TLS servers of OpenSSL and GnuTLS, inside the development container. See README.md.
#
# usage: tools/tlslive/run.sh [--hello] [WORD ...]      only the scenarios with one of these words in their name
#
# Exits with 0 only if every scenario passed.
set -euo pipefail

export DOCKER_CONTEXT=${DOCKER_CONTEXT:-colima-rattle}
DEV=${TLSLIVE_DEV_CONTAINER:-rattle-dev}
WORKSPACE=${TLSLIVE_WORKSPACE:-/work/kurokeep-rattle}
# A command to run the build under, such as a queue for heavy jobs. Empty means none.
read -r -a QUEUE <<<"${TLSLIVE_QUEUE:-}"
RESULTS=$(mktemp)
RUN=tlslive-run-$$-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')

# Only what this run made is removed.
clean_up() {
    local status=$?
    set +e
    rm -f "$RESULTS"
    # What still runs after Ctrl-C. Each command line of this run has its folder in it.
    docker exec "$DEV" pkill -f "/tmp/$RUN/" >/dev/null 2>&1
    docker exec "$DEV" rm -rf "/tmp/$RUN" >/dev/null 2>&1
    exit $status
}
trap clean_up EXIT
trap 'exit 130' INT TERM HUP

echo "== build"
${QUEUE[@]+"${QUEUE[@]}"} docker exec "$DEV" bash -c \
    'cd "$1" && bazel build //tools/tlslive:tlslive 2>&1 | tail -5; exit "${PIPESTATUS[0]}"' build "$WORKSPACE"
# A copy, so that no other build changes it during the run.
docker exec "$DEV" bash -c \
    'mkdir "$2" && cp -L "$1/bazel-bin/tools/tlslive/tlslive" "$2/client" && cp -R "$1/tools/tlslive/driver" "$2/driver"' \
    copy "$WORKSPACE" "/tmp/$RUN"

echo "== $(docker exec "$DEV" openssl version)"
status=0
docker exec -e PYTHONDONTWRITEBYTECODE=1 -e "TMPDIR=/tmp/$RUN" "$DEV" \
    timeout 900 python3 "/tmp/$RUN/driver/main.py" "/tmp/$RUN/client" "$@" | tee "$RESULTS" || status=$?

# A run that stopped early counts as failed, and so does a scenario without a result.
total=$(sed -n 's/^DONE \([0-9]*\) scenarios.*/\1/p' "$RESULTS")
passed=$(grep -c '^PASS ' "$RESULTS" || true)
if [ "$status" != 0 ] || [ -z "$total" ] || [ "$total" != "$passed" ] || [ "$total" -lt 1 ]; then
    echo "== FAILED: $passed of ${total:-?} passed, exit status $status"
    exit 1
fi
echo "== all $total passed"
