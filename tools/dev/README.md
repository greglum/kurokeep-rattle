# Development container

Rattle builds only on x86-64 Linux. After `tools/bootstrap-toolchain.sh` has filled the
`rattle-work` volume, build and start the dev container:

```sh
docker build --platform linux/amd64 -t kurokeep-rattle-dev tools/dev
docker run -d --init --name rattle-dev --platform linux/amd64 \
  -v rattle-work:/work -v "$PWD":/work/kurokeep-rattle -v rattle-bazel:/root/.cache \
  kurokeep-rattle-dev sleep infinity
docker exec rattle-dev bazel build //crates/m0_echo
```

`--init` matters: without it a crashed Bazel server stays as an unreaped process and every
later build hangs waiting for it.

The first build also checks the proofs of Rattle's own library, which takes several minutes.
