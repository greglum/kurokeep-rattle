# pglive

`run.sh` checks [pgwire](../../crates/pgwire), [scram](../../crates/scram) and [tlslink](../../crates/tlslink) against real
PostgreSQL servers, through the client in [pgclient](../../crates/pgclient).

```
tools/pglive/run.sh          # 16, 17 and 18
tools/pglive/run.sh 18
```

It exits with 0 only if every scenario passed on every version. A scenario without a result counts as failed, and so
does a run that stopped early, or a method of logging in without any scenario.

## What it does

1. It builds `//crates/pgclient:pglive` in the development container.
2. It makes keys and certificates for this run, with [driver/certificates.py](driver/certificates.py): RSA, ECDSA and Ed25519
   keys, and a certificate for each kind of signature. **None is in the repository.** They stay in a folder of the development
   container that only its owner can read, and in the servers, until the end of the run.
3. It makes a network without a way out, and connects the development container to it.
4. For each version it starts five servers. Four have no TLS, one for each of `scram-sha-256`, `trust`, `md5` and `password`.
   The password is random and made for this run. It checks the version, that each is really set to its method, and that
   `bytea_output` is `escape`, so that a client has to ask for `hex`.
5. The fifth server has TLS, and rules by role: one role only with TLS, one only without, three that get another method, and one that
   has to show a certificate.
   It is started again whenever it ends, since one scenario shuts it down.
6. It starts [driver/middle.py](driver/middle.py), which has a port for each way to be between the client and that server. Some
   only pass or change the bytes. **Four have a certificate of their own, end the client's TLS and begin another one with the
   server**, so they read everything.
7. It runs `pglive` in the development container, and prints a table.
8. It removes its servers, their volumes, its network, the keys and its copy of the program, and ends the middles, also after a
   failure, Ctrl-C or a closed terminal. It finds the servers by a label that is made for this run, and its processes by the
   folder in their command lines, and touches nothing else.

What the scenarios are and what they found is in [SCENARIOS.md of pgclient](../../crates/pgclient/SCENARIOS.md).

## What it needs

- Docker, with the development container of `tools/dev` running. It needs `python3` and `openssl`.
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

With the images there and the program built, a run on the three versions took 4 minutes. Most of that is over TLS.

This script is not proved, and neither are `pglive` and the programs in `driver`. PostgreSQL's servers are used as they are.
