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
    # Each command line of this run has its folder in it.
    docker exec "$DEV" pkill -f "/tmp/$RUN/" >/dev/null 2>&1
    docker exec "$DEV" rm -rf "/tmp/$RUN" >/dev/null 2>&1
    rm -rf "$OUT"
    exit $status
}
trap clean_up EXIT
trap 'exit 130' INT TERM HUP

echo "== build"
${QUEUE[@]+"${QUEUE[@]}"} docker exec "$DEV" bash -c \
    'cd "$1" && bazel build "//$2:pglive" 2>&1 | tail -5; exit "${PIPESTATUS[0]}"' build "$WORKSPACE" "$PACKAGE"
# A copy, so that no other build changes it during the run.
docker exec "$DEV" bash -c \
    'umask 077 && mkdir "$3" && cp -L "$1" "$3/pglive" && cp -R "$2" "$3/driver" && sha256sum <"$3/pglive"' copy \
    "$WORKSPACE/bazel-bin/$PACKAGE/pglive" "$WORKSPACE/tools/pglive/driver" "/tmp/$RUN"
docker exec "$DEV" bash -c 'mkdir "$1/lab" && python3 "$1/driver/certificates.py" "$1/lab"' certificates "/tmp/$RUN"
docker network create --internal --label "$RUN" "$RUN" >/dev/null
docker network connect "$RUN" "$DEV"

image() { echo "postgres:$(release "$1")@$(digest "$1")"; }

# up VERSION NAME METHOD: starts a server. `bytea_output` is not the default, so that a client has to ask for `hex`.
# A server that ends is started again, for the scenario that shuts it down.
up() {
    docker run -d --name "$RUN-$2" --label "$RUN" --network "$RUN" \
        -e POSTGRES_PASSWORD -e POSTGRES_USER=pglive -e POSTGRES_DB=pglive \
        -e "POSTGRES_HOST_AUTH_METHOD=$3" -e "POSTGRES_INITDB_ARGS=--auth-host=$3" \
        "$(image "$1")" bash -c 'while true; do docker-entrypoint.sh postgres "$@"; sleep 0.2; done' again \
        -c bytea_output=escape -c fsync=off >/dev/null
}

ask() { docker exec "$RUN-$1" psql -U pglive -d pglive -Atc "$2"; }

# ready VERSION NAME METHOD PASSWORD_START: waits, and then checks that the server is set as the scenarios assume.
ready() {
    local i
    for i in $(seq 120); do
        docker exec "$RUN-$2" pg_isready -q -h 127.0.0.1 -U pglive -d pglive && break
        [ "$i" -lt 120 ] || { echo "$2: the server did not start"; docker logs --tail 20 "$RUN-$2"; return 1; }
        sleep 0.5
    done
    local is wanted
    is="$(ask "$2" "select split_part(current_setting('server_version'), ' ', 1)")"
    is+=" $(ask "$2" 'show bytea_output')"
    is+=" $(ask "$2" "select left(rolpassword, 3) from pg_authid where rolname = 'pglive'")"
    is+=" $(ask "$2" "select auth_method from pg_hba_file_rules where type = 'host' and address = 'all'")"
    wanted="$(release "$1") escape $4 $3"
    [ "$is" = "$wanted" ] || { echo "$2: the server is '$is', not '$wanted'"; return 1; }
}

address_of() { docker inspect -f "{{(index .NetworkSettings.Networks \"$RUN\").IPAddress}}" "$RUN-$1"; }

# The first line that fits counts. No line fits a role `pglive_only_...` on the wrong kind of connection.
HBA='local   all all                                trust
hostssl   all pglive_only_tls   all scram-sha-256
hostnossl all pglive_only_clear all scram-sha-256
hostssl   all pglive_clear      all password
hostssl   all pglive_md5        all md5
hostssl   all pglive_trust      all trust
hostssl   all pglive_certificate all scram-sha-256 clientcert=verify-ca
host      all "/^(?!pglive_only_).*$" all scram-sha-256'

# seal VERSION: gives the server `tls` its certificates and its rules, and starts everybody in the middle.
seal() {
    local lab="/tmp/$RUN/lab-$1" i
    docker exec "$DEV" cp -R "/tmp/$RUN/lab" "$lab"
    docker exec "$DEV" bash -c 'cd "$1" && tar -c -- *.crt *.key' certificates "$lab" |
        docker exec -i "$RUN-tls" bash -c 'mkdir /certificates && tar -x --no-same-owner -C /certificates &&
            chown -R postgres /certificates && chmod 700 /certificates && chmod 600 /certificates/*'
    docker exec -e HBA="$HBA" "$RUN-tls" bash -c 'echo "$HBA" >"$PGDATA/pg_hba.conf"'
    ask tls "alter system set ssl_cert_file = '/certificates/rsa_sha256.crt'" >/dev/null
    ask tls "alter system set ssl_key_file = '/certificates/rsa_sha256.key'" >/dev/null
    ask tls "alter system set ssl = on" >/dev/null
    ask tls "select pg_reload_conf()" >/dev/null
    sleep 1
    [ "$(ask tls 'show ssl')" = on ] || { echo "the server has no TLS"; docker logs --tail 5 "$RUN-tls"; return 1; }
    [ "$(ask tls 'select count(*) from pg_hba_file_rules where error is null')" = 8 ] ||
        { echo "the rules are wrong"; ask tls 'select line_number, error from pg_hba_file_rules'; return 1; }
    docker exec -d "$DEV" python3 "/tmp/$RUN/driver/middle.py" "$lab" "$(address_of tls)" 5432
    for i in $(seq 50); do
        docker exec "$DEV" test -f "$lab/ports" && return
        sleep 0.2
    done
    echo "nobody is in the middle"
    return 1
}

# run VERSION NAME [MODE]: one run of pglive, whose lines go to a file.
run() {
    docker exec -e PGLIVE_PASSWORD -e "PGLIVE_LAB=/tmp/$RUN/lab-$1" "$DEV" \
        timeout 400 "/tmp/$RUN/pglive" "$(address_of "$2")" 5432 pglive pglive ${3:+"$3"} \
        >"$OUT/$1.$2" 2>&1 || echo "$1 $2: exit status $?" >>"$OUT/bad"
    local done_line counted
    done_line=$(sed -n 's/^DONE \([0-9]*\) scenarios.*/\1/p' "$OUT/$1.$2")
    counted=$(grep -cE '^(PASS|FAIL) ' "$OUT/$1.$2" || true)
    # A method without a scenario shows nothing, so that is a failure too.
    if [ -z "$done_line" ] || [ "$done_line" != "$counted" ] || [ "$counted" -lt 1 ]; then
        echo "$1 $2: stopped after $counted scenarios: $(tail -3 "$OUT/$1.$2")" >>"$OUT/bad"
    fi
}

for version in "${VERSIONS[@]}"; do
    docker image inspect "$(image "$version")" >/dev/null 2>&1 || docker pull -q "$(image "$version")"
    for method in scram-sha-256 trust md5 password; do up "$version" "$method" "$method"; done
    up "$version" tls scram-sha-256
    ready "$version" scram-sha-256 scram-sha-256 SCR
    ready "$version" trust trust SCR
    ready "$version" md5 md5 md5
    ready "$version" password password SCR
    ready "$version" tls scram-sha-256 SCR
    seal "$version"
    echo "== $(ask scram-sha-256 'select version()')"
    run "$version" scram-sha-256
    run "$version" trust trust
    run "$version" md5 md5
    run "$version" password password
    run "$version" tls tls
    cat "$OUT/$version".* | grep -E '^(FAIL|NOTE) ' || true
    echo "== $version: $(cat "$OUT/$version".* | grep -c '^PASS ') passed"
    servers_down
done

echo "== table"
# One line for each scenario, and one column for each version. The files are named VERSION.METHOD.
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
