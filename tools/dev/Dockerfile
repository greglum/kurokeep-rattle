# Development image for building Kurokeep with the bootstrapped Rattle compiler.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y -qq build-essential git curl ca-certificates musl-tools \
    pkg-config python3 xz-utils zip unzip file time netcat-openbsd && rm -rf /var/lib/apt/lists/*
RUN curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --target x86_64-unknown-linux-musl
ENV PATH=/root/.cargo/bin:$PATH
RUN curl -sSfL -o /usr/local/bin/bazel https://github.com/bazelbuild/bazelisk/releases/latest/download/bazelisk-linux-amd64 \
    && chmod +x /usr/local/bin/bazel
WORKDIR /work/kurokeep-rattle
