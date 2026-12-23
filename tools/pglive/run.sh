#!/usr/bin/env bash
# Runs crates/pgclient's `pglive` against real PostgreSQL servers, and prints a table. See README.md.
#
# usage: tools/pglive/run.sh [VERSION ...]      16 17 18 if none is given
#
# Exits with 0 only if every scenario passed on every version.
set -euo pipefail

export DOCKER_CONTEXT=${DOCKER_CONTEXT:-colima-rattle}
DEV=${PGLIVE_DEV_CONTAINER:-rattle-dev}
WORKSPACE=${PGLIVE_WORKSPACE:-/work/kurokeep-rattle}
# A command to run the build under, such as a queue for heavy jobs. Empty means none.
read -r -a QUEUE <<<"${PGLIVE_QUEUE:-}"
# The package whose `pglive` is run. Another one is of use to try a client that is wrong on purpose.
PACKAGE=${PGLIVE_PACKAGE:-crates/pgclient}
VERSIONS=("$@")
[ ${#VERSIONS[@]} -gt 0 ] || VERSIONS=(16 17 18)

RUN=pglive-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')
# Only for these servers, which are gone in the end.
POSTGRES_PASSWORD=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
export POSTGRES_PASSWORD PGLIVE_PASSWORD=$POSTGRES_PASSWORD
OUT=$(mktemp -d)

# Everything that this script made has the label RUN, and nothing else is touched.
servers_down() {
    local ids
    ids=$(docker ps -aq --filter "label=$RUN")
    [ -z "$ids" ] || xargs docker rm -fv >/dev/null <<<"$ids"
}
clean_up() {
    local status=$?
    set +e
    servers_down
    docker network disconnect "$RUN" "$DEV" >/dev/null 2>&1
    docker network rm "$RUN" >/dev/null 2>&1
    docker exec "$DEV" rm -f "/tmp/$RUN" >/dev/null 2>&1
    rm -rf "$OUT"
    exit $status
}
trap clean_up EXIT
trap 'exit 130' INT TERM

echo "== build"
${QUEUE[@]+"${QUEUE[@]}"} docker exec "$DEV" bash -c \
    "cd $WORKSPACE && bazel build //$PACKAGE:pglive 2>&1 | tail -5; exit \${PIPESTATUS[0]}"
# A copy, so that no other build changes it during the run.
docker exec "$DEV" bash -c "cp -L $WORKSPACE/bazel-bin/$PACKAGE/pglive /tmp/$RUN && sha256sum < /tmp/$RUN"
docker network create --internal --label "$RUN" "$RUN" >/dev/null
docker network connect "$RUN" "$DEV"

# up VERSION METHOD: starts a server. `bytea_output` is not the default, so that a client has to ask for `hex`.
up() {
    docker run -d --name "$RUN-$2" --label "$RUN" --network "$RUN" \
        -e POSTGRES_PASSWORD -e POSTGRES_USER=pglive -e POSTGRES_DB=pglive \
        -e "POSTGRES_HOST_AUTH_METHOD=$2" -e "POSTGRES_INITDB_ARGS=--auth-host=$2" \
        "postgres:$1" -c bytea_output=escape -c fsync=off >/dev/null
}

ask() { docker exec "$RUN-$1" psql -U pglive -d pglive -Atc "$2"; }

# ready METHOD PASSWORD_START: waits, and then checks that the server is set as the scenarios assume.
ready() {
    local i
    for i in $(seq 120); do
        docker exec "$RUN-$1" pg_isready -q -h 127.0.0.1 -U pglive -d pglive && break
        [ "$i" -lt 120 ] || { echo "$1: the server did not start"; docker logs --tail 20 "$RUN-$1"; return 1; }
        sleep 0.5
    done
    local is
    is="$(ask "$1" 'show bytea_output')"
    is+=" $(ask "$1" "select left(rolpassword, 3) from pg_authid where rolname = 'pglive'")"
    is+=" $(ask "$1" "select auth_method from pg_hba_file_rules where type = 'host' and address = 'all'")"
    [ "$is" = "escape $2 $1" ] || { echo "$1: the server is set to '$is', not to 'escape $2 $1'"; return 1; }
}

# run VERSION METHOD [MODE]: one run of pglive, whose lines go to a file.
run() {
    local address
    address=$(docker inspect -f "{{(index .NetworkSettings.Networks \"$RUN\").IPAddress}}" "$RUN-$2")
    docker exec -e PGLIVE_PASSWORD "$DEV" timeout 120 "/tmp/$RUN" "$address" 5432 pglive pglive ${3:+"$3"} \
        >"$OUT/$1.$2" 2>&1 || echo "$1 $2: exit status $?" >>"$OUT/bad"
    local done_line counted
    done_line=$(sed -n 's/^DONE \([0-9]*\) scenarios.*/\1/p' "$OUT/$1.$2")
    counted=$(grep -cE '^(PASS|FAIL) ' "$OUT/$1.$2" || true)
    if [ -z "$done_line" ] || [ "$done_line" != "$counted" ]; then
        echo "$1 $2: stopped after $counted scenarios: $(tail -3 "$OUT/$1.$2")" >>"$OUT/bad"
    fi
}

for version in "${VERSIONS[@]}"; do
    docker image inspect "postgres:$version" >/dev/null 2>&1 || docker pull -q "postgres:$version"
    up "$version" scram-sha-256
    up "$version" trust
    up "$version" md5
    up "$version" password
    ready scram-sha-256 SCR
    ready trust SCR
    ready md5 md5
    ready password SCR
    echo "== $(ask scram-sha-256 'select version()')"
    run "$version" scram-sha-256
    run "$version" trust trust
    run "$version" md5 md5
    run "$version" password password
    cat "$OUT/$version".* | grep -E '^FAIL ' || true
    servers_down
done

echo "== table"
{
    printf 'scenario'
    printf ' %s' "${VERSIONS[@]}"
    echo
    cat "$OUT"/[0-9]*.* | sed -nE 's/^(PASS|FAIL) ([a-z0-9_]+).*/\2/p' | awk '!seen[$0]++' | while read -r name; do
        printf '%s' "$name"
        for version in "${VERSIONS[@]}"; do
            word=$(cat "$OUT/$version".* | sed -nE "s/^(PASS|FAIL) $name(:.*)?\$/\\1/p" | head -1)
            printf ' %s' "${word:-MISSING}"
        done
        echo
    done
} | tee "$OUT/table" | column -t
total=$(($(grep -c . "$OUT/table") - 1))
echo "== $total scenarios, versions: ${VERSIONS[*]}"
[ ! -s "$OUT/bad" ] || cat "$OUT/bad"
if [ -s "$OUT/bad" ] || [ "$total" -lt 1 ] || grep -qE 'FAIL|MISSING' "$OUT/table"; then
    echo "== FAILED"
    exit 1
fi
echo "== all passed"
