#!/usr/bin/env bash
# Runs the conformance suite against crates/kurokeep, with a PostgreSQL of its own. See README.md.
#
# usage: tools/conform/run.sh [ARGUMENTS OF THE SUITE ...]      such as --area HTTP
#
# Exits with the suite's status: 0 only if every selected case passed.
set -euo pipefail

export DOCKER_CONTEXT=${DOCKER_CONTEXT:-colima-rattle}
DEV=${CONFORM_DEV_CONTAINER:-rattle-dev}
WORKSPACE=${CONFORM_WORKSPACE:-/work/kurokeep-rattle}
# Where the scorecard and the logs go, on this machine. It has to be outside the repository's tree: the suite's own
# default is the file with the reference's results.
OUT=${CONFORM_OUT:-}
# The package whose binary is run. Another one is of use to try a gateway that is wrong on purpose.
PACKAGE=${CONFORM_PACKAGE:-crates/kurokeep}
# A command to run the build under, such as a queue for heavy jobs. Empty means none.
read -r -a QUEUE <<<"${CONFORM_QUEUE:-}"
IMAGE=postgres:18.7@sha256:3f8da32bcff266c1338a4b719adafc9d7935e589a8ceb689c68ff3fa550ddc7e

RUN=conform-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')
if [ -z "$OUT" ]; then
    OUT=$(mktemp -d)
    echo "== the results go to $OUT"
fi
mkdir -p "$OUT"
# Only for this server, which is gone in the end.
POSTGRES_PASSWORD=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
export POSTGRES_PASSWORD

# Everything that this script made has the label RUN, and nothing else is touched.
clean_up() {
    local status=$?
    set +e
    docker exec "$DEV" bash -c '
        if [ -s "/tmp/$1/pid" ]; then
            pid=$(cat "/tmp/$1/pid")
            kill "$pid" 2>/dev/null
            for _ in $(seq 50); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
            kill -9 "$pid" 2>/dev/null
        fi
        rm -rf "/tmp/$1"' clean "$RUN" >/dev/null 2>&1
    docker ps -aq --filter "label=$RUN" | xargs docker rm -fv >/dev/null 2>&1
    docker network disconnect "$RUN" "$DEV" >/dev/null 2>&1
    docker network rm "$RUN" >/dev/null 2>&1
    exit $status
}
trap clean_up EXIT
trap 'exit 130' INT TERM HUP

if [ "${CONFORM_BUILD:-yes}" = yes ]; then
    echo "== build"
    ${QUEUE[@]+"${QUEUE[@]}"} docker exec "$DEV" bash -c \
        'cd "$1" && bazel build "//$2:kurokeep" 2>&1 | tail -5; exit "${PIPESTATUS[0]}"' build "$WORKSPACE" "$PACKAGE"
fi

echo "== start"
docker exec "$DEV" mkdir -p "/tmp/$RUN/artifacts" "/tmp/$RUN/staging"
# A copy, so that no other build changes it during the run.
docker exec "$DEV" cp -L "$WORKSPACE/bazel-bin/$PACKAGE/kurokeep" "/tmp/$RUN/kurokeep"
docker network create --internal --label "$RUN" "$RUN" >/dev/null
docker network connect "$RUN" "$DEV"
docker run -d --name "$RUN" --label "$RUN" --network "$RUN" -e POSTGRES_PASSWORD -e POSTGRES_USER=keep -e POSTGRES_DB=keep \
    -e POSTGRES_HOST_AUTH_METHOD=scram-sha-256 -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 \
    "$IMAGE" -c fsync=off >/dev/null
for i in $(seq 120); do
    docker exec "$RUN" pg_isready -q -h 127.0.0.1 -U keep -d keep && break
    [ "$i" -lt 120 ] || { echo "the database did not start"; docker logs --tail 20 "$RUN"; exit 1; }
    sleep 0.5
done
DATABASE=$(docker inspect -f "{{(index .NetworkSettings.Networks \"$RUN\").IPAddress}}" "$RUN")

# Ports that nothing in the container listens on. Other lanes share its network.
read -r PORT OPENAI ANTHROPIC OIDC <<<"$(docker exec "$DEV" python3 -c '
import socket
held = [socket.socket() for _ in range(4)]
for one in held:
    one.bind(("127.0.0.1", 0))
print(*[one.getsockname()[1] for one in held])')"

settings() {
    sed -e "s/@PORT@/$PORT/g" -e "s/@OIDC@/$OIDC/g" -e "s/@RUN@/$RUN/g" "$(dirname "${BASH_SOURCE[0]}")/kurokeep.toml"
}
settings | docker exec -i "$DEV" tee "/tmp/$RUN/kurokeep.toml" >/dev/null
docker exec -d -e "KUROKEEP_DATABASE_URL=postgres://keep:$POSTGRES_PASSWORD@$DATABASE:5432/keep" \
    -e KUROKEEP_OIDC_CLIENT_SECRET=local-fixture-secret "$DEV" bash -c \
    'cd "$1" && echo $$ >"/tmp/$2/pid" && exec "/tmp/$2/kurokeep" serve --config "/tmp/$2/kurokeep.toml" >"/tmp/$2/log" 2>&1' \
    serve "$WORKSPACE" "$RUN"

keep_log() { docker exec "$DEV" cat "/tmp/$RUN/log" >"$OUT/kurokeep.log" 2>/dev/null || true; }
for i in $(seq 120); do
    docker exec "$DEV" python3 -c '
import sys, urllib.request
request = urllib.request.Request("http://127.0.0.1:%s/healthz" % sys.argv[1], headers={"Host": "console.localhost"})
urllib.request.urlopen(request, timeout=2).read()' "$PORT" 2>/dev/null && break
    [ "$i" -lt 120 ] || { echo "the gateway did not start"; keep_log; tail -20 "$OUT/kurokeep.log"; exit 1; }
    sleep 0.5
done

echo "== suite"
STATUS=0
docker exec -e "KEEP_URL=http://127.0.0.1:$PORT" -e "DOUBLE_OPENAI_PORT=$OPENAI" -e "DOUBLE_ANTHROPIC_PORT=$ANTHROPIC" \
    -e "DOUBLE_OIDC_PORT=$OIDC" -e "CONFORMANCE_OUT=/tmp/$RUN/scorecard.json" "$DEV" \
    "$WORKSPACE/conformance/run.sh" "$@" >"$OUT/suite.log" 2>&1 || STATUS=$?
docker exec "$DEV" cat "/tmp/$RUN/scorecard.json" >"$OUT/scorecard.json" || true
keep_log
tail -40 "$OUT/suite.log"
if ! docker exec "$DEV" bash -c 'kill -0 "$(cat "/tmp/$1/pid")"' alive "$RUN" 2>/dev/null; then
    echo "the gateway stopped during the run:"
    tail -5 "$OUT/kurokeep.log"
    [ "$STATUS" -ne 0 ] || STATUS=1
fi
exit "$STATUS"
