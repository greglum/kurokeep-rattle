# authorize

The one decision on whether a request may use a resource or a tool.

> Access is granted only if the app, a grant and the key scope all allow it. Any missing fact denies.

It does no IO, reads no clock and holds no state. The facts, the request and the time are arguments. The answer is `Allow`
or one reason. Loading the facts, and checking the secret of a key or a session, is the work of the caller.

## Functions

| Function | Answer |
| --- | --- |
| `authorize(facts, caller, target, now)` | `Allow`, or `Deny` with the first reason, for a request with a key |
| `authorize_session(facts, who, app, target)` | the same for a person who is signed in to the app, without a key |
| `check_key(facts, caller, now)` | the first six checks alone, before the target is known. Passing them allows nothing |
| `has_app_access(facts, who, app)` | whether the person may open the app. This allows no use of a resource |
| `answer(target, reason)`, `session_answer(reason)` | what the caller is told |
| `http_status(answer)` | 401, 403, or `None` for an error inside a JSON-RPC response |
| `parse_grant(spec)`, `print_grant(grant)` | a grant from the fields that an operator writes, and back |
| `parse_scopes(names)` | the scopes of a new key |
| `parse_operation(name)`, `operation_name(operation)`, `is_valid_id(text)` | the names and ids in them |

A `Target` is one operation on one resource, or one tool of one upstream. A request over several resources, such as a
route, is several decisions.

## The facts that a request needs

All of them can be read in one query, so that they come from one moment:

| Field | Rows |
| --- | --- |
| `key` | the row that the prefix of the key finds, after its secret was compared. `Caller.key` is the `id` of that row |
| `principal` | the owner of the key, or the person who is signed in |
| `app` | the app of the key, or of the session |
| `members` | the groups that this principal is in |
| `grants` | access to this app, for this principal and those groups; grants of this app on the resource, **for every operation**; grants of this principal and those groups on the resource. For a tool, the same on the tool |
| `resources` | the row of the resource, also if it is disabled |
| `tools` | the row of the tool. `available` means: the upstream is enabled, it still lists the tool, and the tool is approved with the definition that it has now |

Rows about others do no harm. They are compared here again and don't count. A row that was left out never allows more.
But these are not rows, and the loader has to get them right:

- **`expires_at: None` means that the key never ends**, and `origin: None` means the management origin. A value that
  could not be read must be an error, and never `None`.
- `revoked`, `enabled` and `available` have to be what the store says.
- `now` and `expires_at` have the same unit. Use the one of the store. If they are cut to seconds, a key can end up to a
  second early.
- A stored scope with an unknown name is left out.
- Without the grants of the app for other operations, `MissingAppGrant` becomes `UngrantedTarget`. Nothing more is
  allowed, but the person is told less.

## What it promises

Each function is total: it cannot panic and it terminates, for every input. Each returns exactly the definition with its
name in `specs/`. These theorems are about the definitions. "Exactly when" is proved in both directions.

| Theorem in `lemmas/` | It says |
| --- | --- |
| `Decided.allow_iff` | `authorize` allows exactly when `Allowed` of `specs/Written.antt` holds: the key is there and is the caller's, is not revoked, has not ended, and is used on no other app's origin; its principal and its app are there and enabled; it has the scope; the principal may open the app; the app has this very grant; the principal or a group of theirs has it; and the resource is there, enabled and of the right kind |
| `Decided.deny_iff` | with a key row, it denies with a reason exactly when the condition of that reason fails and those of all reasons before it hold. So there is one reason, and it depends on nothing else |
| `Decided.no_key` | without a key row it is `UnknownKey` |
| `Decided.session_allow_iff`, `Decided.session_deny_iff` | the same two for `authorize_session` |
| `Exact.access_iff` | `has_app_access` says yes exactly when the row of the app is there and enabled, and the principal or a group of theirs has access to it |
| `FailClosed.fewer_facts_allow_no_more`, `-session` | what is allowed with some rows and scopes is allowed with more of them. So taking rows or scopes away never turns a refusal into `Allow` |
| `FailClosed.empty_denies`, `-session` | without any facts, everything is refused |
| `FailClosed.no_grants_no_use` | without any grants, nothing can be used |
| `FailClosed.later_allows_no_more` | with the same facts, a key never gets more by waiting |
| `Narrow.key_and_scope_and_grants` | a request with a key is allowed exactly when the key passes its checks, has the scope, **and** its owner would be allowed without it |
| `Narrow.scopes_add_nothing` | so no scope gives a key more than its owner has in that app |
| `Narrow.key_refused_for_every_target` | what `check_key` refuses, `authorize` refuses with the same reason, whatever the target is |
| `Narrow.no_call_on_a_resource` | `mcp.call` on a resource is never allowed, whatever is granted |
| `Narrow.publishers_get_nothing`, `-key` | a publisher grant changes no decision |
| `Private.ungranted_targets_look_alike` | two targets that need the same scope, and that the app has no grant on, get the same decision |
| `Private.rows_stay_hidden` | every refusal but `Unavailable` stays the same whatever resources and tools there are. `Unavailable` is only said to someone who has every grant |
| `Private.no_access_and_no_grant_sound_alike` | no access to the app and no grant on the resource are both told as `Forbidden` |
| `Private.tools_sound_alike` | every refusal of a tool that is not about the key itself is told as `UnknownTool` |
| `Rows.same_target_is`, `Rows.same_target_itself` | a grant fits a target exactly when it names the same resource and operation, or the same tool, byte for byte |
| `Rows.scope_iff`, `open_iff`, `knows_iff`, `app_iff`, `person_iff`, `ready_iff` | each search finds something exactly when there is such a row |
| `GrantText.print_parsed` | what `parse_grant` accepts, `print_grant` writes with the same fields |
| `GrantText.parse_printed` | what `print_grant` writes, `parse_grant` reads as the same grant |
| `GrantText.refused_is_no_grant` | fields that `parse_grant` refuses are those of no grant |
| `GrantWords.*_words` | the fields of each of the six types, one by one |
| `GrantWords.no_grant_of_calls` | fields with the operation `mcp.call` are never accepted |
| `Names.parse_name`, `Names.only_the_name` | each operation has one name, and no other text is read as it |
| `Scopes.scopes_are_those_named` | the accepted scopes are those in the list, each once, and never `model.decide` |
| `Scopes.parse_written_scopes` | a list with at least one scope, without repeats and without `model.decide`, is kept as it is |
| `Tables.*` | the answers, the status codes, the names, and which kind serves what, one by one |

`Tables` and `GrantWords` name every entry. So they fail if someone changes a table, even if the code is changed in the
same way.

Matching is equality. **There are no patterns**: `*` in a grant is an id that no resource can have.

Each check goes once through its list. A grant of a group also goes through `members` when it fits the target or the app.
So the work is at most the number of grants times the number of memberships. The number of steps is not proved.

## The order of the checks, and what is told

The first check that fails gives the reason. The status is 401 where a better key would help, and else 403.

| | Reason | Told on a resource | Status | Told on a tool | In a session |
| --- | --- | --- | --- | --- | --- |
| 1 | `UnknownKey` | `InvalidApiKey` | 401 | the same | |
| 2 | `RevokedKey` | `ApiKeyRevoked` | 401 | the same | |
| 3 | `ExpiredKey` | `ApiKeyExpired` | 401 | the same | |
| 4 | `DisabledPrincipal` | `PrincipalDisabled` | 403 | the same | `Unauthenticated`, 401 |
| 5 | `DisabledApp` | `AppDisabled` | 403 | the same | `Forbidden` |
| 6 | `WrongOrigin` | `OriginMismatch` | 403 | the same | |
| 7 | `MissingScope` | `ForbiddenScope` | 403 | `UnknownTool` | |
| 8 | `NoAppAccess` | `Forbidden` | 403 | `UnknownTool` | `Forbidden` |
| 9 | `UngrantedTarget` | `Forbidden` | 403 | `UnknownTool` | `Forbidden` |
| 10 | `MissingAppGrant` | `ForbiddenAppGrant` | 403 | (not possible) | `ForbiddenAppGrant` |
| 11 | `MissingUserGrant` | `ForbiddenUserGrant` | 403 | `UnknownTool` | `ForbiddenUserGrant` |
| 12 | `Unavailable` | `ForbiddenResource` | 403 | `UnknownTool` | `ForbiddenResource` |

The row of the resource is looked at last. So whoever guesses ids learns nothing: an id that does not exist, and one that
the app has no grant on, are both `Forbidden`. Only the holder of all grants hears that a resource is disabled.

`ForbiddenAppGrant`, `ForbiddenUserGrant` and `ForbiddenResource` say more than `Forbidden`. The app API shows this as a
hint. The interfaces for models leave the hint out and say `Forbidden` for all of them.

## Where the rules come from

The rules are those of Kurokeep `v0.5`. Paths and lines are of its source at `bc347fc9`.

| Rule | Source |
| --- | --- |
| The operations, their names, and which kind serves them | `crates/kernel/src/authz.rs:10-68` |
| All conditions on app, grants and resource in one conjunction | `crates/kernel/src/authz.rs:84-127` |
| Which refusal says what, and when nothing more is said | `crates/kernel/src/authz.rs:129-177` |
| Access to an app | `crates/kernel/src/authz.rs:179-199` |
| No row for the key, its principal or its app: 401 | `crates/access/src/api_key_auth.rs:222-260` |
| Revoked, ended (at the moment itself too), principal disabled, app disabled, other origin, in this order | `crates/access/src/api_key_auth.rs:277-341` |
| Unknown stored scopes are left out | `crates/access/src/api_key_auth.rs:390-394` |
| A key has the scopes that it lists, and no others | `crates/kernel/src/api_key.rs:151-155` |
| The scope is checked before the grants | `crates/resources/src/openai_gateway/chat.rs:49` |
| The session of a disabled person is no session | `crates/access/src/session.rs:129-143` |
| Tools: the grants, and when a tool is available | `crates/resources/src/mcp/upstream_tools.rs:76-105` |
| Tools: one answer for every refusal | `crates/resources/src/mcp/upstream_call.rs:24-25`, `81-91` |
| The fields of each type of grant, without `mcp.call` | `crates/access/src/grant_spec.rs:11-115` |
| The form of an id | `crates/kernel/src/id.rs:10-17` |
| The scopes of a new key | `crates/access/src/api_keys.rs:144-171` |

### What differs

- `v0.5` runs one statement for the decision and a second one for the reason, so a change in between could give a
  reason that never was true. Here both come from the same facts.
- `v0.5` checks a key and a grant in separate statements. If the facts are loaded in one query, a key that is revoked in
  between is seen.
- In a list of scopes with several faults, the first fault in this order is named: an unknown name, an empty list,
  `model.decide`. In `v0.5` an unknown name fails while the body is read, with the message of that reader.

A client sees the same status codes and error codes, provided that the caller of this crate words the answers as above.

## Decisions

- **`Reason` and `Answer` are two types.** The reason is for the audit record and names the check. The answer is for the
  caller and says no more than they may know. Never send a reason.
- **`UngrantedTarget` is its own reason**, though it is told like `NoAppAccess`. An operator who reads the audit record
  needs the difference.
- **The rate limit is not here.** `v0.5` counts a request between checks 6 and 7
  (`crates/access/src/api_key_auth.rs:343-379`). So call `check_key`, take from the limit, then call `authorize`.
- **Don't offer `authorize_session` for tools.** `v0.5` has no such way in. The function answers for any target, by the
  grants alone.
- **A grant on a tool has no written form here.** `print_grant` answers `None` for it. In `v0.5` it has its own body.
- **Three kinds**, as in `v0.5`. A new kind is a new row in `serves` and in `Tables.served_only`.

## Checked

- `bazel build //crates/authorize:all` exits 0 with no axioms. `BUILD.bazel` turns no check off.
- `bazel test //crates/authorize:authorize_test` passes 39 tests.
- Four of them go through **every combination** of the facts that matter: 32,768 requests with a key, 2,048 in a session,
  16,384 calls of a tool, and 16 ways into an app. Rows of other apps, people, groups and resources lie beside them. The
  expected answers come from the SQL statements of `v0.5`, run by a separate program on the same rows. A checksum over all
  answers in order has to agree, and so does the number of times that each answer was given.
- The others replay conformance cases:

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

Each of these changes was made alone in a copy. The code no longer gave the answer of its definition:

| Change | Open goal |
| --- | --- |
| a key still works at the moment it ends | `decide-is_current-returns` |
| a revoked key that has also ended is said to be ended | `decide-key_refusal-returns-then-not-is_current` |
| a resource that the app has no grant on is said to need an app grant | `decide-use_refusal-returns-then-not-app_knows` |
| a missing grant of the person is said to be one of the app | `decide-use_refusal-returns-then-not-person_may` |
| the scope is not checked | `decide-authorize-returns` |
| a session works in a disabled app | `decide-authorize_session-returns` |
| a disabled app can be opened | `decide-has_app_access-returns` |
| without a key row, `check_key` finds nothing wrong | `decide-check_key-returns-else-key` |
| a key works on every origin | `decide-fits_origin-returns` |
| the row of another key counts | `decide-is_known-returns-then-principal_there` |
| everyone is a member of every group that has one | `rows-is_this_member-returns` |
| a publisher may open the app | `rows-opens-returns-then-principal-who-2` |
| a grant of any app counts | `rows-lets_app-returns-in-AppResource` |
| a disabled resource is ready | `rows-carries_out-returns-then-serves` |
| a tool that is not available is ready | `rows-is_this_tool-returns-then-same` |
| a tool of another upstream counts | `rows-is_this_tool-returns` |
| a grant for one operation counts for all | `matching-same_target-returns-then-same_thing` |
| a vector resource serves `model.embed` | `matching-serves-returns-in-ModelEmbed` |
| a tool needs the scope `model.generate` | `matching-needed-returns-in-Call` |
| the reason for refusing a tool is told | `answers-answer-returns` |
| a signed-in person is told that the app is disabled | `answers-session_answer-returns-in_default` |
| `UnknownTool` has the status 404 | `answers-http_status-returns-in-UnknownTool` |
| an id can have 41 bytes | `grant_text-is_valid_id-returns-then-starts_with_letter` |
| an id can have a `:` | `grant_text-is_id_byte-returns` |
| `mcp.call` can be granted on a resource | `grant_text-is_grantable-returns-in-McpCall` |
| a grant of a person may name a group too | `grant_text-user_resource-returns-in-Ok` |
| a missing group is said to be a missing app | `grant_text-group_app-returns-in-Err` |
| a publisher grant is written as access to the app | `grant_text-print_grant-returns-in-Publisher` |
| `model.embed` is read as `model.generate` | `names-parse_operation-returns-then-same-5` |
| `model.embed` is written as `model.decide` | `names-operation_name-returns-in-ModelEmbed` |
| a scope is kept twice | `scopes-with_scope-returns` |
| a key may have `model.decide` | `scopes-is_for_keys-returns-in-ModelDecide` |
| an empty list of scopes is accepted | `scopes-parse_scopes-returns` |

These were made in the code **and** in the definitions, so that the two still agree. Each makes a theorem false, and its
proof fails, or that of a step to it:

| Change | Where it fails |
| --- | --- |
| an ended key is seen before a revoked one | `order_goes_up` in `Order.antt` |
| the scope is not checked | `order_goes_up` in `Order.antt`, `key_refused_for_every_target` in `Narrow.antt` |
| access to the app is checked before the scope | `order_goes_up` in `Order.antt` |
| `UngrantedTarget` is never said, so a missing app grant is named to everyone | `order_goes_up` and `session_order_goes_up` in `Order.antt`, `session_allow_iff` in `Decided.antt` |
| without a key row, everything is allowed | `allow_iff` and `no_key` in `Decided.antt`, `empty_denies` in `FailClosed.antt` |
| a key still works at the moment it ends | `current_iff` in `Exact.antt` |
| a grant of any group counts for everyone | `person_iff` in `Rows.antt` |
| a grant for one operation counts for all | `same_target_is` in `Rows.antt` |
| a publisher may open the app | `open_iff` in `Rows.antt`, `publishers_get_nothing` in `Narrow.antt` |
| a disabled app can be opened | `access_iff` in `Exact.antt` |
| a disabled resource is ready | `ready_iff` in `Rows.antt` |
| a tool that is not available is ready | `ready_iff` in `Rows.antt` |
| an SQL resource serves `mcp.call` | `serves_no_call` in `Narrow.antt`, `served_only` in `Tables.antt` |
| `UngrantedTarget` is told as a missing app grant | `no_access_and_no_grant_sound_alike` in `Private.antt`, and `Tables.antt` |
| the reason for refusing a tool is told | `tools_sound_alike` in `Private.antt` |
| an unknown key has the status 403 | `statuses` in `Tables.antt` |
| `mcp.call` can be granted on a resource | `no_call` in `GrantWords.antt`, `for_grants` in `Tables.antt` |
| a publisher grant is written as access to the app | `parse_printed` in `GrantText.antt`, `publisher_words` in `GrantWords.antt` |
| two operations have the same name | `parse_name` in `Names.antt`, `names` in `Tables.antt` |
| a scope is kept twice | `with_once` in `Scopes.antt` |

Two such changes make no theorem false, and only a test refuses them: ids of 41 bytes (the test of `ADMIN-005`), and a
missing group that is said to be a missing app (`a_missing_field_is_named`).

## Not proved

- **The definitions themselves.** That `specs/Written.antt` says what an operator expects is for a reader to judge. It is
  short, and it is the file to read.
- **The facts.** Nothing is said about whether the rows are true, complete or fresh. See the list above for what the
  loader has to get right.
- **The secret of a key, and the session.** Both are checked before.
- **Changes in between.** The decision holds for the moment at which the facts were read.
- **Timing.** The time depends on the grants of the caller, on the ids, and on which check fails. So it can tell a
  careful observer more than the answer does. What the caller loads for an id that does not exist weighs more.
- **The number of steps.** Every function terminates, and no bound on its work is proved.
- **The form of an id.** No theorem says which bytes or lengths `is_valid_id` accepts. The definition does, and a test.
- **Which error a refused grant or list of scopes gets.** The theorems say that no good grant is refused and that no bad
  one is accepted. That a missing group is `BadGroup`, that an unused field is seen before a missing one, and the order
  of the `ScopeError`s rest on the definitions and on tests.
- **Grants on collections and documents.** `v0.5` has more grants below a vector resource
  (`crates/resources/src/search/execute.rs:305-324`). They are not here.

## The files

- [specs/Written.antt](specs/Written.antt): what has to hold, as statements. **Read this one first.**
- [specs/Matching.antt](specs/Matching.antt), [specs/Decide.antt](specs/Decide.antt),
  [specs/Answers.antt](specs/Answers.antt): how it is computed.
- [specs/Names.antt](specs/Names.antt), [specs/Scopes.antt](specs/Scopes.antt),
  [specs/GrantText.antt](specs/GrantText.antt): names, scopes and written grants.
- `lemmas/`: the theorems above and the steps to them. `proofs/`: the invariants of the loops.
