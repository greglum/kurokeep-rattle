#!/bin/bash
# Bootstraps the pinned Rattle compiler inside an x86-64 Linux container.
# The checkout and compiler live in the docker volume `rattle-work`:
#   /work/rattle                      pinned source
#   /work/rattle/rattle/build/rattle  the compiler
# Needs docker with linux/amd64 support and AVX2 (Rosetta works on Apple silicon),
# 32 GiB of memory for the container, and several hours.
set -euo pipefail
PIN=${RATTLE_PIN:-3237c1496bb7566637d2bacf51c67d8c984d4e56}
exec docker ${DOCKER_CONTEXT:+--context "$DOCKER_CONTEXT"} run --rm --name rattle-bootstrap \
  --platform linux/amd64 -v rattle-work:/work -e PIN="$PIN" ubuntu:24.04 bash -c '
set -euo pipefail
grep -q avx2 /proc/cpuinfo || { echo "this machine does not expose AVX2" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq build-essential git curl ca-certificates musl-tools pkg-config python3 xz-utils zip unzip file time >/dev/null
curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal
. "$HOME/.cargo/env"
curl -sSfL -o /usr/local/bin/bazel https://github.com/bazelbuild/bazelisk/releases/latest/download/bazelisk-linux-amd64
chmod +x /usr/local/bin/bazel
[ -d /work/rattle/.git ] || git clone -q https://github.com/anthropics/rattle.git /work/rattle
cd /work/rattle
git fetch -q origin "$PIN" || true
git checkout -q "$PIN"
(cd antt && rustup target add x86_64-unknown-linux-musl)
cd rattle
time ./bootstrap.sh
ls -la build/rattle
'
