# storelive

`run.sh` checks [ledgerstore](../../crates/ledgerstore) against real PostgreSQL servers: whether it does what the model
in [ledger](../../crates/ledger) does, also with many connections at once and after crashes.

```
tools/storelive/run.sh          # 16, 17 and 18
tools/storelive/run.sh 18
STORELIVE_GROUPS="rules order" tools/storelive/run.sh 18
```

It exits with 0 only if every scenario passed on every version. A scenario without a result counts as failed, and so
does a group that stopped early.

## What it does

1. It builds `//crates/ledgerstore:storelive` in the development container.
2. It makes a network without a way out, and connects the development container to it.
3. For each version it starts two servers with a random password that is made for this run, checks their version, and
   makes the tables of `schema/ledger.sql` in each. One has the defaults of PostgreSQL. The other doesn't wait for the
   disk, and is only for the comparison with the model.
4. It runs each group of scenarios in the development container, and prints a table.
5. It removes its servers, their volumes, its network and its copy of the program, also after a failure, Ctrl-C or a
   closed terminal. It finds them by a label that is made for this run, and touches nothing else.

## The scenarios

Each has databases of its own. Most have a clock that the test sets.

| Group | Scenario | What it checks |
| --- | --- | --- |
| `agreement` | `model_agreement` | 3000 random sequences of 36 operations, with the seeds 0 to 2999. The model runs in memory. Each answer, and in the end each row and each report, has to be the same. A difference is made shorter first, and then shown. Each of 47 answers has to come up at least once |
| `order` | `pairs_in_order` | Two operations at once. The first one is stopped before each of its steps. The other one has to wait or not, as the locks say, and both answers have to fit one order |
| | `two_starts` | Two gateways start at the same moment. Only the later one is alive |
| | `start_during_work` | A gateway starts while others hold, dispatch and settle without a pause. It gets in, and none of the old ones gets anything after that |
| `rules` | `owner_of_a_row` | The ways of a call through `Calls`. Without the right to a row nobody dispatches it or lets it go |
| | `owner_in_doubt` | A hold and a `Dispatch` whose commit got lost are taken back, and leave no hold |
| | `second_dispatch` | Two workers dispatch one call. One of them may send it |
| | `others_dispatch_is_kept` | A `Dispatch` that got lost is taken back. That of another worker stays |
| | `window_grows_twice` | A row stays for the longest window that was announced |
| | `window_after_deletion` | A longer window doesn't make the key of a deleted row good again |
| | `clock_steps_back` | Nor does a clock that steps back |
| | `time_after_the_locks` | A hold that waited is made at the time when it got its locks |
| | `late_limit` | A limit that arrives late doesn't replace a newer one |
| | `forget_by_key` | Rows under one key are deleted from old to new, and nothing that is held is deleted |
| | `opposite_order` | Those that lock many rows do it at the same time, over rows that lie in the opposite order, without a deadlock |
| | `settlement_too_large` | `AmountTooLarge` and `TotalTooLarge` write nothing |
| | `lock_takes_too_long` | A lock that somebody else keeps |
| | `standby_wait_is_canceled`, `standby_never_comes` | A commit that is only on this server is not taken for a commit |
| `crashes` | `crash_of_connection` | Each operation, with the connection cut, the answer lost, the last batch late, the server process terminated before and after a step, and a server that hangs, at each step. The store finds out what happened, or the next gateway starts |
| `servercrash` | `crash_of_server` | Seven operations, with the whole server killed at each step |
| `crowd` | `crowd` | 32 workers and one that cleans up, with every kind of limit so small that it is reached. In the end every sum is within its limit and every total is the sum of its rows |
| `timing` | `timing` | How long a hold, a `Dispatch` and a settlement take, and the round trips of each operation. It has no limit that it checks |

The harms are done by a relay between the store and the server. It counts the batches of the store, so it knows which
step comes next.

## What it needs

- Docker, with the development container of `tools/dev` running.
- The images of PostgreSQL 16.16, 17.12 and 18.7. Each is pinned in the script by its version and its sha256 digest. It
  pulls the ones that are missing, and doesn't remove them.
- **An arm64 host.** The digests name the images for arm64. For another processor, put its digests into `digest` in the
  script. To test a newer version, change `release` and `digest` together.

| Variable | Default | |
| --- | --- | --- |
| `DOCKER_CONTEXT` | `colima-rattle` | the Docker context |
| `STORELIVE_DEV_CONTAINER` | `rattle-dev` | the development container |
| `STORELIVE_WORKSPACE` | `/work/kurokeep-rattle` | this repository, in that container |
| `STORELIVE_GROUPS` | all | the groups to run. `smoke` is a short `agreement` |
| `STORELIVE_QUEUE` | none | a command to run the build under, such as a queue for heavy jobs |
| `STORELIVE_PACKAGE` | `crates/ledgerstore` | the package whose `storelive` is run, to try a store that is wrong on purpose |

This script is not proved, and neither is `storelive`. PostgreSQL's servers are used as they are.

**Not tried:** a server that runs out of disk or memory, a disk that loses what it said it had written, a change to a
standby after a crash, and a network that delivers wrong bytes.
