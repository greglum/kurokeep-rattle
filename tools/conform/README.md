# conform

`run.sh` runs the [conformance suite](../../conformance) against [kurokeep](../../crates/kurokeep), the gateway's binary,
with a PostgreSQL server of its own.

```
CONFORM_OUT=/some/folder tools/conform/run.sh                 # all cases
CONFORM_OUT=/some/folder tools/conform/run.sh --area HTTP     # what follows goes to the suite
```

It exits with the suite's status, so 0 means that every selected case passed. It also fails if the gateway stopped during
the run.

## What it does

1. It builds `//crates/kurokeep` in the development container, and takes a copy, so that another build can't change the
   binary during the run.
2. It makes a network without a way out, connects the development container to it, and starts PostgreSQL there with a
   random password that is made for this run. The database starts empty: the gateway makes its tables.
3. It looks for four free ports, writes the settings of [kurokeep.toml](kurokeep.toml) with them, and starts the gateway.
4. The suite's own script starts the doubles of the model vendors and of the OIDC issuer, and runs the cases.
5. It writes `scorecard.json`, `suite.log` and `kurokeep.log` to `CONFORM_OUT`, and stops and removes what it started,
   also after a failure or Ctrl-C. It finds its containers by a label that is made for this run, and touches nothing else.

The client secret in the script and the operator in the settings are the public ones of
[conformance/README.md](../../conformance/README.md). They open nothing but the suite's double.

## What it needs

- Docker, with the development container of `tools/dev` running.
- The image of PostgreSQL 18.7, which is pinned by its digest **for arm64**. For another processor, change `IMAGE`.

| Variable | Default | |
| --- | --- | --- |
| `CONFORM_OUT` | a new temporary folder | where the results go. Keep it out of the repository: the suite's scorecard there is the reference's |
| `CONFORM_BUILD` | `yes` | `no` runs what was built last |
| `CONFORM_PACKAGE` | `crates/kurokeep` | the package whose binary `kurokeep` is run |
| `CONFORM_WORKSPACE` | `/work/kurokeep-rattle` | this repository, in the development container |
| `CONFORM_DEV_CONTAINER` | `rattle-dev` | the development container |
| `CONFORM_QUEUE` | none | a command to run the build under, such as a queue for heavy jobs |
| `DOCKER_CONTEXT` | `colima-rattle` | the Docker context |
