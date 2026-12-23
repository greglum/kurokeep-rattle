# What the build of authorize refuses

Each change below was made in a copy without tests, so that only a proof could refuse it. A copy without a change was built
beside them each time, and passed.

## In the code alone

The function no longer gives the answer of its definition, or no longer counts what the definition counts.

| Change | Open goal |
| --- | --- |
| a definition may be 33 deep | `tools-is_within-returns-in-Json` |
| it may have any number of values | the same |
| its text in the store may have any length | the same |
| its full size may be anything | the same |
| the annotations have the two caps of the schema | `tools-annotations_fit-returns-in-Present` |
| the full size of the schema has the cap of its text in the store | `tools-can_be_called-returns` |
| what was not measured fits | `tools-is_within-returns-in-Unknown` |
| **one call of `count` is gone** in the search for a membership | `rows-is_member-loop-i-preserved` and `-returns-then-is_this_member-clause-counted` |
| the same in the search for access to the app | `rows-can_open-loop-i-preserved` and `-returns-then-opens-clause-counted` |
| the same in the search for a scope | `rows-has_scope-loop-i-preserved` and `-returns-then-same_operation-clause-counted` |
| a row counts twice | `rows-count-returns` |
| ids may have 41 bytes | `caps-id_fits-returns` |
| 5,000 grants fit | `caps-counts_fit-returns` |
| the id in a publisher grant is not measured | `caps-grant_fits-returns-in-Publisher` |
| `authorize` does not ask for the caps | `decide-authorize-returns` |
| `authorize_session` does not | `decide-authorize_session-returns` |
| `check_key` does not | `decide-check_key-returns` and `-returns-else-key` |
| `has_app_access` does not | `decide-has_app_access-returns` |
| without a decision the status on `/mcp` is 200 | `answers-mcp_status-returns-in_default` |
| elsewhere it is 403 | `answers-http_status-returns-in_default` |
| the clock of the store is not asked for a tool | `key-is_live_in_store-returns-in-Call` |
| the key is checked against the clock of the store and not that of the program | `decide-decide-returns-in-Some` and the others of `decide` |
| a missing scope is told for a tool | `answers-mcp_answer-returns-in-MissingScope` |
| a model carries out `mcp.call` | `matching-serves-returns-in-McpCall` |
| a publisher grant opens the app | `rows-opens-returns-then-principal-who-2` |
| without a key row it is `UnknownKey` on the origin for previews too | `key-without_key-returns` |
| a key with an end never ends | `key-is_current-returns-in-At` |
| a key is served on the origin for previews | `key-takes_keys-returns-in-Preview` |
| the origin for previews fits every app | `key-fits_origin-returns-in-Preview` |
| a disabled person can open an app | `decide-decide_access-returns-then-app_enabled` |
| with a key, a missing grant of the person is told | `answers-gateway_answer-returns-in-MissingUserGrant` |
| the scope is checked first on `/mcp` | `decide-entry_refusal-returns-then-not-has_needed_scope-2` |
| a missing grant has the status 403 on `/mcp` | `answers-mcp_status-returns-in-Forbidden` |
| a tool without an approved hash can be called | `tools-is_as_approved-returns-else-approved` |
| a tool of a disabled upstream, or one that was removed, can be called (two changes) | `tools-can_be_called-returns` |
| a key may have the scope `model.decide` | `decide-has_needed_scope-returns` |

## In the code and in the definition

The two were changed alike. This makes a theorem false, and its proof fails, or that of a step to it. Where the proof names
the part that is gone, it was fitted to the changed definition first.

| Change | Where it fails |
| --- | --- |
| a definition may be 33 deep, have any number of values, or have a text of any length in the store (three changes) | `within_iff` in `Tools.antt` |
| the annotations have the two caps of the schema | `fit_iff`, the step to `called_iff`, in `Tools.antt` |
| the full size of the schema has the cap of its text in the store | `called_iff` in `Tools.antt` |
| what was not measured fits | `within_iff` in `Tools.antt` |
| the memberships are not counted | `every_row_counts` and `every_membership_counts` in `Work.antt` |
| the scopes are not counted | `every_row_counts` in `Work.antt` |
| ids may have 41 bytes | `target_iff`, `grant_iff`, `tool_iff`, `key_iff`, `app_iff` and `texts_iff` in `Caps.antt` |
| 5,000 grants fit | `counts_iff` in `Caps.antt` |
| `authorize` does not ask for the caps | `over_cap_refuses`, `allowed_iff`, `denied_iff` and two more in `Shipped.antt` |
| without a decision the status on `/mcp` is 200, with the code of a refusal | `without_a_decision` in `Told.antt` |
| the clock of the store is not asked for a tool | `live_iff` in `Exact.antt` |
| the key is checked against the clock of the store | `exact` in `Exact.antt`, `resources_ignore_the_store` in `Clocks.antt`, `key_refused_for_every_target` in `Narrow.antt` |
| a missing scope is told for a tool | `last_five`, the step to `tools_sound_alike`, in `Outside.antt`, and `Told.antt` |
| a model carries out `mcp.call` | `serves_no_call`, the step to `no_call_on_a_resource` with and without a key, in `Narrow.antt`, and `Tables.antt` |
| a publisher grant opens the app | `use_alike` and `publishers_open_nothing` in `Publishers.antt`, `open_iff` in `Rows.antt` |
| without a key row it is `UnknownKey` on the origin for previews too | `empty_denies` in `FailClosed.antt`, `no_key` and `preview_refuses` in `Decided.antt` |
| a key with an end never ends | `current_iff` in `Exact.antt` |
| a key is served on the origin for previews | `served_iff` and `origin_iff` in `Exact.antt`, `preview_refuses` in `Decided.antt`, `empty_denies` in `FailClosed.antt` |
| a disabled person can open an app | `access_iff` in `Exact.antt` |
| with a key, a missing grant of the person is told | `after_scope` and `on_gateway`, the steps to `gateway_tells_no_more` and `no_hint_with_a_key`, in `Outside.antt`, and `Told.antt` |
| the scope is checked first on `/mcp` | `order_goes_up` in `Order.antt`, `mcp_tells_no_more` in `Outside.antt`, `orders` in `Told.antt` |
| a missing grant has the status 403 on `/mcp` | `statuses_on_mcp` in `Told.antt` |
| a tool without an approved hash can be called | `approved_iff` in `Tools.antt` |
| a tool of a disabled upstream can be called | `called_iff` in `Tools.antt` |
| a key may have the scope `model.decide` | `needed_iff` in `Exact.antt` |

## False statements

The code and the definitions stayed as they are, and a statement was made false: that a store **ahead** of the program
changes nothing (`Clocks.antt`), that a grant of access can be left out like one to publish (`Publishers.antt`), and that a
tool is told as `UnknownTool` to someone who may **not** open the app (`Outside.antt`). In each, the step that needs the
true condition fails. This shows that the proof uses the condition.

## Not made again

`src/grant_text.rt` and `src/names.rt` are as in the first version of this crate, and `src/scopes.rt` but for a counter. The
breaks that were made in them then were not made again.
