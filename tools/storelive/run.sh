#!/usr/bin/env bash
# Runs crates/ledgerstore's `storelive` against real PostgreSQL servers, and prints a table. See README.md.
#
# usage: tools/storelive/run.sh [VERSION ...]      16 17 18 if none is given
#
# Exits with 0 only if every scenario passed on every version.
set -euo pipefail

export DOCKER_CONTEXT=${DOCKER_CONTEXT:-colima-rattle}
DEV=${STORELIVE_DEV_CONTAINER:-rattle-dev}
WORKSPACE=${STORELIVE_WORKSPACE:-/work/kurokeep-rattle}
# A command to run the build under, such as a queue for heavy jobs. Empty means none.
read -r -a QUEUE <<<"${STORELIVE_QUEUE:-}"
# The package whose `storelive` is run. Another one is of use to try a store that is wrong on purpose.
PACKAGE=${STORELIVE_PACKAGE:-crates/ledgerstore}
# Which groups of scenarios to run.
read -r -a GROUPS_WANTED <<<"${STORELIVE_GROUPS:-agreement order rules crashes servercrash crowd timing}"
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
VERSIONS=("$@")
[ ${#VERSIONS[@]} -gt 0 ] || VERSIONS=(16 17 18)

# release VERSION: the minor version that is tested. digest VERSION: the image of it, for arm64.
release() {
    case $1 in
    16) echo 16.16 ;;
    17) echo 17.12 ;;
    18) echo 18.7 ;;
    *) echo "no image is pinned for version $1" >&2 && return 1 ;;
    esac
}
digest() {
    case $1 in
    16) echo sha256:3adddbb168971a92f5e43d7ad6e2f9e3d0e3586788993eae967c653844628537 ;;
    17) echo sha256:25d7ddff033c235c4b4e88271cbb401ad75d2fc90a9cc5f8a1d65c6421bc7ab7 ;;
    18) echo sha256:3f8da32bcff266c1338a4b719adafc9d7935e589a8ceb689c68ff3fa550ddc7e ;;
    esac
}
for version in "${VERSIONS[@]}"; do release "$version" >/dev/null; done
image() { echo "postgres:$(release "$1")@$(digest "$1")"; }

RUN=storelive-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')
# Only for these servers, which are gone in the end.
POSTGRES_PASSWORD=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
export POSTGRES_PASSWORD STORELIVE_PASSWORD=$POSTGRES_PASSWORD
OUT=$(mktemp -d)

# Everything that this script made has the label RUN, and nothing else is touched.
clean_up() {
    local status=$? ids
    set +e
    ids=$(docker ps -aq --filter "label=$RUN")
    [ -z "$ids" ] || xargs docker rm -fv >/dev/null <<<"$ids"
    docker network disconnect "$RUN" "$DEV" >/dev/null 2>&1
    docker network rm "$RUN" >/dev/null 2>&1
    docker exec "$DEV" rm -f "/tmp/$RUN" >/dev/null 2>&1
    rm -rf "$OUT"
    exit $status
}
trap clean_up EXIT
trap 'exit 130' INT TERM HUP

echo "== build"
${QUEUE[@]+"${QUEUE[@]}"} docker exec "$DEV" bash -c \
    'cd "$1" && bazel build "//$2:storelive" 2>&1 | tail -${3}; exit "${PIPESTATUS[0]}"' \
    build "$WORKSPACE" "$PACKAGE" "${STORELIVE_BUILD_LINES:-5}"
# A copy, so that no other build changes it during the run.
docker exec "$DEV" bash -c 'cp -L "$1" "$2" && sha256sum < "$2"' copy \
    "$WORKSPACE/bazel-bin/$PACKAGE/storelive" "/tmp/$RUN"
docker network create --internal --label "$RUN" "$RUN" >/dev/null
docker network connect "$RUN" "$DEV"

# up VERSION KIND: starts a server. `quick` doesn't wait for the disk, and is only for the comparison with the model.
# `durable` has the defaults of PostgreSQL. A server that a scenario kills starts again in the same container.
up() {
    local settings=(-c max_connections=300)
    [ "$2" = durable ] || settings+=(-c fsync=off)
    docker run -d --name "$RUN-$1-$2" --label "$RUN" --network "$RUN" --shm-size 256m \
        -e POSTGRES_PASSWORD -e POSTGRES_USER=storelive -e POSTGRES_HOST_AUTH_METHOD=scram-sha-256 \
        --entrypoint bash "$(image "$1")" \
        -c 'while true; do docker-entrypoint.sh postgres "$@"; sleep 0.2; done' server "${settings[@]}" >/dev/null
}

# ready VERSION KIND: waits for the server, checks its version, and makes the empty tables.
ready() {
    local name=$RUN-$1-$2 i is
    for i in $(seq 240); do
        docker exec "$name" pg_isready -q -h 127.0.0.1 -U storelive && break
        [ "$i" -lt 240 ] || { echo "$1 $2: the server did not start"; docker logs --tail 20 "$name"; return 1; }
        sleep 0.25
    done
    is=$(docker exec "$name" psql -U storelive -d postgres -Atc \
        "select split_part(current_setting('server_version'), ' ', 1)")
    [ "$is" = "$(release "$1")" ] || { echo "$1 $2: the server is '$is'"; return 1; }
    docker exec "$name" psql -U storelive -d postgres -qc 'CREATE DATABASE ledger_empty'
    docker exec -i "$name" psql -U storelive -d ledger_empty -q -v ON_ERROR_STOP=1 \
        <"$HERE/$PACKAGE/schema/ledger.sql"
}

# run VERSION KIND GROUP: one run of storelive, whose lines go to a file.
run() {
    local address done_line
    address=$(docker inspect -f "{{(index .NetworkSettings.Networks \"$RUN\").IPAddress}}" "$RUN-$1-$2")
    docker exec -e STORELIVE_PASSWORD "$DEV" timeout 1800 "/tmp/$RUN" "$address" 5432 storelive "$3" \
        >"$OUT/$1.$3" 2>&1 || echo "$1 $3: exit status $?" >>"$OUT/bad"
    done_line=$(grep -c "^DONE $3: 0 failed" "$OUT/$1.$3" || true)
    [ "$done_line" = 1 ] || echo "$1 $3: did not end well: $(tail -3 "$OUT/$1.$3")" >>"$OUT/bad"
}

kind_of() { case $1 in agreement | smoke) echo quick ;; *) echo durable ;; esac; }

for version in "${VERSIONS[@]}"; do
    docker image inspect "$(image "$version")" >/dev/null 2>&1 || docker pull -q "$(image "$version")"
done

for version in "${VERSIONS[@]}"; do
    kinds=$(for group in "${GROUPS_WANTED[@]}"; do kind_of "$group"; done | sort -u)
    for kind in $kinds; do up "$version" "$kind"; done
    for kind in $kinds; do ready "$version" "$kind"; done
    echo "== PostgreSQL $(release "$version"), load: $(docker exec "$DEV" cat /proc/loadavg)"
    for group in "${GROUPS_WANTED[@]}"; do
        run "$version" "$(kind_of "$group")" "$group"
        cat "$OUT/$version.$group"
    done
    for kind in $kinds; do docker rm -fv "$RUN-$version-$kind" >/dev/null; done
done

echo "== table"
awk -v versions="${VERSIONS[*]}" '
    /^(PASS|FAIL) / {
        parts = split(FILENAME, path, "/")
        split(path[parts], file, ".")
        name = $2
        sub(/:$/, "", name)
        if (!(name in seen)) { seen[name] = 1; order[++count] = name }
        if (word[file[1], name] != "FAIL") word[file[1], name] = $1
    }
    END {
        columns = split(versions, version, " ")
        printf "scenario"
        for (i = 1; i <= columns; i++) printf " %s", version[i]
        print ""
        for (n = 1; n <= count; n++) {
            printf "%s", order[n]
            for (i = 1; i <= columns; i++) {
                result = word[version[i], order[n]]
                printf " %s", (result == "" ? "MISSING" : result)
            }
            print ""
        }
    }' "$OUT"/[0-9]*.* >"$OUT/table"
column -t "$OUT/table"
total=$(($(grep -c . "$OUT/table") - 1))
echo "== $total scenarios, versions: ${VERSIONS[*]}"
[ ! -s "$OUT/bad" ] || cat "$OUT/bad"
if [ -s "$OUT/bad" ] || [ "$total" -lt 1 ] || grep -qE 'FAIL|MISSING' "$OUT/table"; then
    echo "== FAILED"
    exit 1
fi
echo "== all passed"
