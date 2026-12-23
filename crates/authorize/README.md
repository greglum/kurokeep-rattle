# authorize

The one decision on whether a request may use a resource or a tool.

> Access is granted only if the app, a grant and the key scope all allow it. Any missing fact denies.

It does no IO, reads no clock and holds no state. The facts, the request and the time are arguments. The answer is yes, or
one reason. Loading the facts, and checking the secret of a key or a session, is the work of the caller.

## Functions

| Function | Answer |
| --- | --- |
| `authorize(surface, facts, caller, target, now)` | `Allow`, or `Deny` with the first reason, for a request with a key |
| `authorize_session(facts, who, app, resource, operation)` | `Permit`, or `Refuse` with the first reason, for a person who is signed in to the app, without a key |
| `check_key(facts, caller, now)` | the seven checks on the key alone, before the target is known. Passing them allows nothing |
| `has_app_access(facts, who, app)` | whether the person is enabled and may open the app. This allows no use of a resource |
| `rows_fit(facts)` | whether there are few enough rows. The three functions that decide ask for it |
| `gateway_answer(reason)`, `mcp_answer(target, reason)`, `session_answer(reason)` | what the caller is told, on each surface |
| `http_status(answer)`, `mcp_status(answer)`, `mcp_code(era, answer)` | the status, and the code of the JSON-RPC error |
| `code(answer)`, `message(surface, answer, operation)` | the words in the body |
| `serves(kind, operation)` | which kind of resource carries out what |
| `parse_grant`, `print_grant`, `parse_scopes`, `parse_operation`, `operation_name`, `is_valid_id` | grants, scopes, names and ids as an operator writes them |

A `Target` is one operation on one resource, or one tool of one upstream. A request over several resources, such as a
route, is several decisions.

## A read that fails is a refusal, never a default

If a row or a field can't be read, or its value is none that the type has, **refuse the request** as if the store were
down: 503, `unavailable` (`api_key_auth.rs:240-248`). Don't put another value in its place. No type here has a case that
an error could fall into by accident, so these are the ones to watch:

| Field | The value that a failed read must never become |
| --- | --- |
| `Key.expiry` | `Never`. It is only for a stored null |
| `Caller.origin` | `Management`. A host that is none of the configured ones is refused before this |
| `Key.revoked`, `Tool.removed` | `false` |
| `Principal.enabled`, `App.enabled`, `Resource.enabled`, `Tool.upstream_enabled`, `Tool.approved` | `true` |
| `Tool.approved_hash` | the hash of the definition. A stored null is `None`, and denies |
| `Tool.schema_bytes`, `Tool.annotations` | 0, or `Absent`. `Absent` is only for a stored null |
| `Key.scopes`, `Grant` | another operation than the stored one |
| `Resource.kind` | the kind that fits the request |

**A row that is left out is safe.** So is a stored scope with an unknown name that is left out, as v0.5 does
(`api_key_auth.rs:390-394`). `FailClosed.fewer_facts_allow_no_more` proves it for any number of rows and scopes. It also
covers a row or a request that is worse than the true one: revoked, disabled, not approved, removed, an earlier end, no
approved hash, a larger size, or the origin for previews. A wrong id, kind, operation or hash of a definition is not
covered.

`At` takes an `i64` and compares with `now`, in one unit. Use the one of PostgreSQL's binary format: microseconds since
2000-01-01. Every time that the store can hold is one, with both infinities, so no conversion can fail or round. A loader
that uses another unit, and meets a time that has no value in it, refuses the request.

## What the caller does

The lines are of the earlier gateway, Kurokeep v0.5 at `bc347fc9`, below `crates/` if nothing else is said.

**Before the decision**

1. Refuse a host that is no configured origin. Give the kind of the origin that it is: `Management`, `OfApp` with the id
   of the app, or `Preview` (`kernel/src/config/limits.rs:121-127`, `server/src/origin_paths.rs:36-42`).
2. For a request with a key: refuse `Preview` before you look for the key (`access/src/api_key_auth.rs:192-199`).
   `check_key` with facts without a key gives this answer too.
3. On `/mcp`: refuse an `Origin` header that is not this origin, with an empty 403 (`api_key_auth.rs:163-173`, `205`).
4. Find the key by its prefix, which is unique (`migrations/0004_api_keys.sql:8`). Compare the hash of the whole secret in
   constant time (`api_key_auth.rs:267`). Only if it fits is `Caller.key` the `id` of that row. If there is no row, or the
   secret does not fit, leave `Facts.key` empty.
5. For a session: check that it is not revoked or over, and that it is of this host, this kind and this app
   (`access/src/session.rs:138-153`, `kernel/src/context.rs:342-356`). For a change, check the CSRF token too
   (`session.rs:188`, `239`).

**The facts**

6. Read them in one statement or one snapshot, so that they are of one moment.
7. `now` comes from one clock, in the unit of the ends, and is never rounded. v0.5 uses the clock of the program for the
   key (`api_key_auth.rs:289`) and that of the database for a tool (`resources/src/mcp/upstream_tools.rs:84`).
8. `members`: the groups of this principal and of no one else (`migrations/2018_groups.sql:20`).
9. `grants`: only those that name this principal or one of these groups with this app, this app with this resource **for
   every operation**, and this principal or one of these groups with this resource. For a tool, the same with the tool.
   The operation comes from the row, never from the request.
10. `resources`, `tools`: the row with this id, also if it is disabled. There is at most one, because the ids are primary
    keys. The searches here take any row that fits, so two rows with one id would count as the better of the two.
11. Ask `rows_fit`. If it says no, answer 503 as for a failed read.

Rows about others do no harm to the decision, because they are compared here again. **They do harm to the time it takes.**
Without the grants of the app for other operations, `MissingAppGrant` becomes `UngrantedTarget`: nothing more is allowed,
but a person in a session is told less.

**Between the checks**

12. The rate limit is not here. v0.5 counts a request after the checks on the key and before the others
    (`api_key_auth.rs:344-379`). So call `check_key`, take from the limit, then call `authorize`.
13. A route: whether it is enabled and belongs to the app (`resources/src/routing/runtime.rs:59-67`). Then one decision
    for each of its targets.
14. Whether the revision of the resource has the capability (`resources/src/requests.rs:84-90`).

**After it**

15. Put the `Reason` in the audit record, and send only the `Answer`. **Never send a reason.**
16. Before **each** step to an upstream, load the facts again and decide again, and go on only if it still says `Allow`.
    v0.5 does so before the first request, before a fallback `initialize`, before `notifications/initialized` and before
    `tools/call` (`resources/src/mcp/upstream_call.rs:249`, `259`, `265`, `267`, with `306-320`). What this crate does not
    see has to be the same as at first: the definition of the tool with its hash, and the registration, which is the
    endpoint, the credential, the private network setting and the time of the last change (`upstream_call.rs:285-301`,
    `upstream_tools.rs:102`).
17. When a grant is written, check that `serves(kind, operation)` (`access/src/admin_grants.rs:44-52`). Without this a grant
    can be stored that never allows anything.

## What it promises

Each function is total: it cannot panic and it terminates, for every input. Each returns exactly the definition with its
name in `specs/`. These theorems are about the definitions. "Exactly when" is proved in both directions.

| Theorem in `lemmas/` | It says |
| --- | --- |
| `Decided.allow_iff` | on both surfaces, `authorize` allows exactly when `Allowed` of `specs/Written.antt` holds: the key is there and is the caller's, is not revoked, has not ended, and is used on the management origin or the one of its app; its principal and its app are there and enabled; it has the scope, and that is one for keys; the principal may open the app; the app has this very grant; the principal or a group of theirs has it; and the resource is there, enabled and of the right kind, or the tool can be called |
| `Decided.deny_iff` | with a key row, it denies with a reason exactly when the condition of that reason fails and those of all reasons before it hold, in the order of the surface |
| `Decided.no_key`, `preview_refuses` | without a key row it is `UnknownKey`, and on the origin for previews it is always `PreviewOrigin` |
| `Decided.session_allow_iff`, `session_deny_iff` | the same two for `authorize_session` |
| `Exact.access_iff` | `has_app_access` says yes exactly when the rows of the principal and of the app are there and enabled, and the principal or a group of theirs has access to the app |
| `Told.orders`, `order_in_a_session` | the three orders of the checks, by name |
| `FailClosed.fewer_facts_allow_no_more`, `-session`, `fewer_facts_open_no_more` | what is allowed with facts that are fewer or worse, and for a worse origin, is allowed with the true ones |
| `FailClosed.later_allows_no_more` | with the same facts, a key never gets more by waiting |
| `FailClosed.empty_denies`, `-session`, `no_grants_no_use` | without any facts everything is refused, and without any grants nothing can be used |
| `Outside.gateway_tells_no_more` | take any two sets of facts with the same rows for the key, its principal and its app, and two targets that need the same scope. If the holder of the key is refused in both, they are told the same |
| `Outside.mcp_tells_no_more` | the same on `/mcp`, if the two also agree on whether the principal may open the app, and both targets are resources or both are tools |
| `Outside.no_hint_with_a_key` | with a key, no answer is one of the three hints |
| `Outside.tools_sound_alike` | once the principal may open the app, every refusal of a tool is `UnknownTool`, a missing scope too |
| `Private.ungranted_targets_look_alike`, `-session` | two targets that the app has no grant on get the same decision |
| `Private.rows_stay_hidden`, `-session` | every refusal but the last stays the same whatever resources and tools there are |
| `Narrow.key_and_scope_and_grants` | a request with a key is allowed exactly when the key passes its checks, has the scope, **and** its owner may do it in that app |
| `Narrow.scopes_add_nothing` | so no scope gives a key more than a session of its owner has |
| `Narrow.no_key_decides` | a key is never allowed `model.decide`, whatever its row lists |
| `Narrow.key_refused_for_every_target` | what `check_key` refuses, `authorize` refuses with the same reason, whatever the target and the surface |
| `Narrow.no_call_on_a_resource` | `mcp.call` on a resource is never allowed, whatever is granted |
| `Narrow.publishers_get_nothing`, `-key`, `publishers_open_nothing` | a publisher grant changes no decision |
| `Tools.called_iff`, `approved_iff` | a tool can be called exactly when each of its conditions holds. No approved hash fits no definition |
| `Work.bound_in_rows`, `bound_with_caps` | how much one decision looks at. See below |
| `Rows.same_target_is`, `same_target_itself` | a grant fits a target exactly when it names the same resource and operation, or the same tool, byte for byte |
| `Rows.scope_iff`, `open_iff`, `knows_iff`, `app_iff`, `person_iff`, `ready_iff` | each search finds something exactly when there is such a row |
| `GrantText.print_parsed`, `parse_printed`, `refused_is_no_grant` | what `parse_grant` accepts, `print_grant` writes with the same fields, and back. Fields that it refuses are those of no grant |
| `GrantWords.*_words`, `no_grant_of_calls` | the fields of each of the six types. `mcp.call` is never accepted |
| `Names.parse_name`, `only_the_name` | each operation has one name, and no other text is read as it |
| `Scopes.scopes_are_those_named`, `parse_written_scopes` | the accepted scopes are those in the list, each once, and never `model.decide` |
| `Told.*`, `Tables.*` | the answers, statuses, codes, messages, names, and which kind serves what, one by one |

`Told`, `Tables` and `GrantWords` name every entry. So they fail if someone changes a table, even if the code is changed in
the same way.

Matching is equality. **There are no patterns**: `*` in a grant is an id that no resource can have.

That `Unavailable` is only given to someone who has every grant follows from `deny_iff`, not from `rows_stay_hidden`.

### What someone with a key can learn

From a refusal on the interfaces for models: the state of their own key, person and app, and whether the key has the scope.
On `/mcp` also whether they may open the app. Nothing else: not whether the resource exists or is disabled, who has a grant,
or which one is missing. This is what `gateway_tells_no_more` and `mcp_tells_no_more` say. That a request is allowed is of
course visible, and so is the time that it takes.

### How much one decision looks at

For G grants, M memberships, S scopes, R resources and T tools it is at most S + 2 × G × (2 + M) + R + T rows. The code
counts each row that it looks at, and its contract keeps the count within `work_bound` (`src/decide.rt`). `rows_fit` allows
512 memberships, 4,096 grants, 16 resources, 16 tools and 64 scopes, so the most is 4,210,784. Looking at a row compares a
constant number of numbers and strings, each once over its length.

**Load by the rules above and it is far less**, because only grants of groups cost memberships, and each of those is about
one app or one target. The count could be too low without a proof failing, if a loop forgot to count. A test compares it
with exact numbers.

## The order of the checks, and what is told

The first check that fails gives the reason. With a key, on the interfaces for models:

| | Reason | Answer | Status | `code` | Source |
| --- | --- | --- | --- | --- | --- |
| 1 | `PreviewOrigin` | `NotFound` | 404 | `not_found` | `access/src/api_key_auth.rs:192-199` |
| 2 | `UnknownKey` | `InvalidApiKey` | 401 | `invalid_api_key` | `252-258`, `267-273` |
| 3 | `RevokedKey` | `ApiKeyRevoked` | 401 | `api_key_revoked` | `277-285` |
| 4 | `ExpiredKey` | `ApiKeyExpired` | 401 | `api_key_expired` | `289-297` |
| 5 | `DisabledPrincipal` | `PrincipalDisabled` | 403 | `principal_disabled` | `301-311` |
| 6 | `DisabledApp` | `AppDisabled` | 403 | `app_disabled` | `315-325` |
| 7 | `WrongOrigin` | `OriginMismatch` | 403 | `origin_mismatch` | `329-339` |
| 8 | `MissingScope` | `ForbiddenScope` | 403 | `forbidden` | `resources/src/openai_gateway/chat.rs:51-52`, `anthropic_gateway/mod.rs:113-114` |
| 9 to 13 | `NoAppAccess`, `UngrantedTarget`, `MissingAppGrant`, `MissingUserGrant`, `Unavailable` | `Forbidden` | 403 | `forbidden` | `openai_gateway/mod.rs:35-92`, `anthropic_gateway/mod.rs:41-73` |

With a key on `/mcp`. The first seven are the same, and keep their status. All others are an error inside a 200:

| | Reason | On a resource | On a tool | Status | Legacy code | Modern code | Source |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `PreviewOrigin` | `NotFound` | the same | 404 | -32601 | -32601 | `kernel/src/api_key.rs:110-116` |
| 2 to 4 | the key | as above | the same | 401 | -32001 | -32001 | the same |
| 5 to 7 | the key | as above | the same | 403 | -32002 | empty body | the same, `76-78` |
| 8 | `NoAppAccess` | `AppRefused` | `AppRefused` | 200 | -32002 | -32602 | `resources/src/mcp/mod.rs:202-210`, `mcp/wire.rs:304-312` |
| 9 | `MissingScope` | `ForbiddenScope` | `UnknownTool` | 200 | -32002, tool -32602 | -32602 | `mcp/tools.rs:296-297`, `upstream_call.rs:66`, `81` |
| 10 to 13 | the grants and the row | `Forbidden` | `UnknownTool` | 200 | -32002, tool -32602 | -32602 | `mcp/tools.rs:103-107`, `upstream_call.rs:87` |

In a session. The three hints are shown here and nowhere else (`kernel/src/authz.rs:129-177`):

| | Reason | Answer | Status | Source |
| --- | --- | --- | --- | --- |
| 1 | `PersonOff` | `Unauthenticated` | 401 | `access/src/session.rs:143` |
| 2 | `AppOff` | `Forbidden` | 403 | `kernel/src/authz.rs:148`, `174` |
| 3 | `NoAccess` | `Forbidden` | 403 | `149-152`, `174` |
| 4 | `UngrantedResource` | `Forbidden` | 403 | `153`, `174` |
| 5 | `AppLacksGrant` | `ForbiddenAppGrant` | 403 | `165` |
| 6 | `PersonLacksGrant` | `ForbiddenUserGrant` | 403 | `168` |
| 7 | `ResourceOff` | `ForbiddenResource` | 403 | `171` |

With a key, a client sees the same status, code and message as from v0.5 for these refusals, if the caller of this crate
builds the body around them. **In a session only the status and the code are here.** The message and the text of the three
hints are for the caller to write (`kernel/src/authz.rs:165-173`). Three places on `/mcp` have words of their own that are
not here either:

- A tool for searches takes `search.query` or `vector.search`. Ask for each. If both are `MissingScope`, v0.5 says "This API
  key lacks search.query or vector.search scope." (`mcp/tools.rs:323-329`).
- `resources/read` looks at the grants before the scope, and has its own messages (`mcp/mod.rs:376-410`).
- The listings leave out what the key can't use (`mcp/tools.rs:145-214`, `mcp/mod.rs:324-327`).

## Where the other rules come from

| Rule | Source |
| --- | --- |
| The operations, their names, and which kind serves them | `kernel/src/authz.rs:10-68` |
| All conditions on app, grants and resource in one conjunction | `kernel/src/authz.rs:84-127` |
| Access to an app, after the check on the person | `kernel/src/authz.rs:179-199`, `access/src/session.rs:143`, `api_key_auth.rs:301` |
| No scope `model.decide` for a key | `access/src/api_keys.rs:147-168`, `resources/src/decide/mod.rs:71`, `76` |
| When a tool can be called | `resources/src/mcp/upstream_tools.rs:50-57`, `76-104`, `170-171` |
| The caps on a definition, 64 KiB and 8 KiB, with every number written in full | `resources/src/mcp/schema_check.rs:24-26`, `schema_check/validate.rs:73-87` |
| The fields of each type of grant, without `mcp.call` | `access/src/grant_spec.rs:11-115` |
| The form of an id | `kernel/src/id.rs:10-17` |
| The scopes of a new key | `access/src/api_keys.rs:144-171` |

### What differs

- **There are caps.** Someone in more than 512 groups, or a decision with more rows than `rows_fit` allows, gets 503. v0.5
  has no such cap. The one on grants is never met before the one on groups: a kind has at most three operations, so someone
  in 512 groups has at most 1 + 512 + 3 + 3 × (1 + 512) = 2,055 grants for one resource, loaded by the rules above.
- v0.5 runs one statement for the decision and a second one for the reason, so a change in between could give a reason
  that never was true. Here both come from the same facts.
- v0.5 checks a key and a grant in separate statements. If the facts are loaded in one, a key that is revoked in between
  is seen.
- `model.decide` with a key is a missing scope here. v0.5 has no interface where a key could ask for it.
- In a list of scopes with several faults, the first fault in this order is named: an unknown name, an empty list,
  `model.decide`. In v0.5 an unknown name fails while the body is read, with the message of that reader.

## Decisions

- **Reasons and answers are different types.** The reason is for the audit record and names the check. The answer is for
  the caller and says no more than they may know.
- **A session has its own reasons.** So `session_answer` has an answer for each, and none is about a key.
- **`authorize_session` takes a resource and no tool**, because v0.5 has no such way in.
- **`has_app_access` is a bool.** Its callers in v0.5 only ask yes or no, after a check on the session or the key.
- **A grant on a tool has no written form here.** `print_grant` answers `None` for it. In v0.5 it has its own body.
- **Three kinds**, as in v0.5. A new kind is a new row in `serves` and in `Tables.served_only`.

## Checked

- `bazel build //crates/authorize:all` exits 0 with no axioms. `BUILD.bazel` turns no check off.
- `bazel test //crates/authorize:authorize_test` passes 53 tests in about 20 seconds.
- Six of them go through **every combination** of the states below. What a caller sees is compared with v0.5: the status,
  the code and the message, on `/mcp` for both ways to speak, and in a session which hint. Rows of other apps, people,
  groups and resources lie beside the ones that matter.

| Test | States | What varies |
| --- | --- | --- |
| `every_state_of_a_key` | 13,824, three times: chat, chat on `/mcp`, a tool | no key row, a wrong secret or the right one; 4 origins; principal and app each missing, of someone else, disabled or enabled; revoked; 6 ends, with the smallest and the largest number; the scope; no grants, the app alone, or all |
| `every_use_of_a_resource` | 50,176, on both interfaces for keys | 9 bits of grants with two groups; no row, or each kind disabled or enabled; all 7 operations; the scope |
| `every_use_in_a_session` | 25,088 | the same without the scope |
| `every_state_of_a_session` | 384 | principal, app, three grants, and the row |
| `every_call_of_a_tool` | 37,120 | 7 bits of grants; no row, or each of the 144 states of its upstream, approval, removal, hash and two sizes; the scope |
| `every_way_into_an_app` | 128 | 3 bits of access, principal, app |

**Where the expected numbers come from.** `oracle/reference.py` is a translation by hand of the SQL and the Rust checks of
v0.5, for SQLite and Python, with the lines beside each rule. It is not v0.5 itself: a mistake in the translation would be
one here too. `oracle/sweeps.py` prints a checksum and the counts for each test, and never sees an answer of this crate:

```
python3 crates/authorize/oracle/sweeps.py          # prints the numbers
python3 crates/authorize/oracle/sweeps.py --check  # compares them with those in src/tests/every.rt
```

The refusal of `model.decide` with a key is the one rule there that no single line of v0.5 states.

The other tests compare the counts and caps with exact numbers, and replay conformance cases:

| Area | Cases |
| --- | --- |
| Keys | `AUTH-002`, `004`, `005`, `006`, `007`, `010` |
| Grants | `GRANT-001`, `002`, `003`, `004`, `007`, `010`, `011`, `012` |
| Models | `GW-CHAT-030`, `GW-EMB-008`, `GW-EMB-009`, `GW-ANTH-017`, `GW-MODELS-003`, `004`, `006` |
| Tools and routes | `MCP-006`, `MCP-007`, `ROUTE-019` |
| Administration | `ADMIN-002`, `004`, `005`, `011` |

Only the decision in these cases is replayed: which requests are allowed, and the answer. The envelope, the listings, that
nothing was dispatched, and that a row is really gone after a change need the HTTP surface. `AUTH-001`, `003`, `008`,
`009`, `011`, `012`, `020` to `032` and `040` to `045`, `GRANT-005`, `006`, `008` and `009`, `ROUTE-013` and `020`, and
`MCP-011` to `013` and `015` need it altogether. So do the unique ids and the unknown apps of `ADMIN-004` and `005`.

### What the build refuses

Each of these changes was made alone in a copy without tests, so that only a proof could refuse it. First in the code
alone, where it no longer gives the answer of its definition:

| Change | Open goal |
| --- | --- |
| a key with an end never ends | `decide-is_current-returns-in-At` |
| a key is served on the origin for previews | `decide-takes_keys-returns-in-Preview` |
| the origin for previews fits every app | `decide-fits_origin-returns-in-Preview` |
| a disabled person can open an app | `decide-has_app_access-returns-then-app_enabled` |
| with a key, a missing grant of the person is told | `answers-gateway_answer-returns-in-MissingUserGrant` |
| the scope is checked first on `/mcp` | `decide-entry_refusal-returns-then-not-has_needed_scope-2` |
| a missing grant has the status 403 on `/mcp` | `answers-mcp_status-returns-in-Forbidden` |
| a tool without an approved hash can be called | `tools-is_as_approved-returns-else-approved` |
| a tool of a disabled upstream, one that was removed, or one with a schema over the cap can be called (three changes) | `tools-can_be_called-returns` |
| a key may have the scope `model.decide` | `decide-has_needed_scope-returns` |
| 5,000 grants fit | `decide-rows_fit-returns` |
| a row counts twice | `rows-count-returns` |

Then in the code **and** in the definition, so that the two still agree. Each makes a theorem false, and its proof fails,
or that of a step to it:

| Change | Where it fails |
| --- | --- |
| a key with an end never ends | `current_iff` in `Exact.antt` |
| a key is served on the origin for previews | `served_iff` and `origin_iff` in `Exact.antt`, `preview_refuses` in `Decided.antt` |
| a disabled person can open an app | `access_iff` in `Exact.antt` |
| with a key, a missing grant of the person is told | `gateway_tells_no_more` at its step `after_scope`, and `no_hint_with_a_key`, in `Outside.antt`; `refusals_on_the_gateway` in `Told.antt` |
| the scope is checked first on `/mcp` | `order_goes_up` in `Order.antt`, `mcp_tells_no_more` in `Outside.antt`, `orders` in `Told.antt` |
| a missing grant has the status 403 on `/mcp` | `statuses_on_mcp` in `Told.antt` |
| a tool without an approved hash can be called | `approved_iff` in `Tools.antt` |
| a tool of a disabled upstream can be called | `called_iff` in `Tools.antt` |
| a tool with a schema over the cap can be called | `called_iff` in `Tools.antt` |
| a key may have the scope `model.decide` | `needed_iff` in `Exact.antt` |
| 5,000 grants fit | `bound_with_caps` in `Work.antt` |

`src/grant_text.rt` and `src/names.rt` are as in the first version of this crate, and `src/scopes.rt` but for a counter. The
breaks that were made in them then were not made again.

## Not proved

- **The definitions themselves.** That `specs/Written.antt` says what an operator expects is for a reader to judge. It is
  short, and it is the file to read.
- **The facts.** Nothing is said about whether the rows are true, complete or fresh.
- **The secret of a key, and the session.** Both are checked before.
- **Changes in between.** The decision holds for the moment at which the facts were read.
- **Timing.** The time depends on the grants of the caller, on the ids, and on which check fails. So it can tell a careful
  observer more than the answer does. What the caller loads for an id that does not exist weighs more.
- **That the count is exact.** It is proved to be small enough, and compared in a test.
- **The bytes compared.** The bound is on rows. `rows_fit` has no cap on the length of an id, a name or a hash. The bound is
  stated for the two functions that decide, not for `has_app_access`.
- **The form of an id.** No theorem says which bytes or lengths `is_valid_id` accepts. The definition does, and a test.
- **Which error a refused grant or list of scopes gets.** That a missing group is `BadGroup`, that an unused field is seen
  before a missing one, and the order of the `ScopeError`s rest on the definitions and on tests.
- **Grants on collections and documents.** v0.5 has more grants below a vector resource
  (`resources/src/search/execute.rs:305-324`). They are not here.

## The files

- [specs/Written.antt](specs/Written.antt): what has to hold, as statements. **Read this one first.**
- [specs/Matching.antt](specs/Matching.antt), [specs/Tools.antt](specs/Tools.antt),
  [specs/Decide.antt](specs/Decide.antt), [specs/Answers.antt](specs/Answers.antt),
  [specs/Words.antt](specs/Words.antt), [specs/Work.antt](specs/Work.antt): how it is computed.
- [specs/Names.antt](specs/Names.antt), [specs/Scopes.antt](specs/Scopes.antt),
  [specs/GrantText.antt](specs/GrantText.antt): names, scopes and written grants.
- `lemmas/`: the theorems above and the steps to them. `proofs/`: the invariants of the loops.
- [oracle/reference.py](oracle/reference.py), [oracle/sweeps.py](oracle/sweeps.py): where the expected numbers of the large
  tests come from.
