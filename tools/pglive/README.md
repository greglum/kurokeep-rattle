# pglive

`run.sh` checks [pgwire](../../crates/pgwire) and [scram](../../crates/scram) against real PostgreSQL servers,
through the client in [pgclient](../../crates/pgclient).

```
tools/pglive/run.sh          # 16, 17 and 18
tools/pglive/run.sh 18
```

It exits with 0 only if every scenario passed on every version. A scenario without a result counts as failed, and so
does a run that stopped early, or a method of logging in without any scenario.

## What it does

1. It builds `//crates/pgclient:pglive` in the development container.
2. It makes a network without a way out, and connects the development container to it.
3. For each version it starts four servers, one for each of `scram-sha-256`, `trust`, `md5` and `password`, with a
   random password that is made for this run. It checks the version, that each is really set to its method, and that
   `bytea_output` is `escape`, so that a client has to ask for `hex`.
4. It runs `pglive` in the development container, and prints a table.
5. It removes its servers, their volumes, its network and its copy of the program, also after a failure, Ctrl-C or a
   closed terminal. It finds them by a label that is made for this run, and touches nothing else.

What the scenarios are and what they found is in [SCENARIOS.md of pgclient](../../crates/pgclient/SCENARIOS.md).

## What it needs

- Docker, with the development container of `tools/dev` running.
- The images of PostgreSQL 16.16, 17.12 and 18.7. Each is pinned in the script by its version and its sha256 digest. It
  pulls the ones that are missing, and doesn't remove them.
- **An arm64 host.** The digests name the images for arm64. For another processor, put its digests into `digest` in the
  script. To test a newer version, change `release` and `digest` together.

| Variable | Default | |
| --- | --- | --- |
| `DOCKER_CONTEXT` | `colima-rattle` | the Docker context |
| `PGLIVE_DEV_CONTAINER` | `rattle-dev` | the development container |
| `PGLIVE_WORKSPACE` | `/work/kurokeep-rattle` | this repository, in that container |
| `PGLIVE_QUEUE` | none | a command to run the build under, such as a queue for heavy jobs |
| `PGLIVE_PACKAGE` | `crates/pgclient` | the package whose `pglive` is run, to try a client that is wrong on purpose |

With the images there and the program built, a run on the three versions took about 50 seconds.

This script is not proved, and neither is `pglive`. PostgreSQL's servers are used as they are.
