# Conformance cases

One line per case: id, what it asserts, and the Kurokeep source file the expectation came from.
Source paths are relative to the root of the existing Kurokeep repository.
`python3 -m suite.catalog` writes this file from the `@case` lines; do not edit it by hand.

**Provisional** cases carry an expectation that source did not settle. The note says why. Confirm
them against a running Kurokeep before treating a failure as a defect of the target.

351 cases, 9 provisional.

## GW-CHAT: OpenAI chat completions

- `GW-CHAT-001` JSON completion has the OpenAI object shape, the vendor's text and finish_reason stop. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-CHAT-002` JSON completion reports the vendor's token usage. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-CHAT-003` SSE opens with the assistant role, carries the text in deltas, ends with a finish chunk and [DONE]. Source: `crates/resources/src/openai_gateway/stream.rs`.
- `GW-CHAT-004` stream_options.include_usage adds one last chunk with empty choices and the usage. Source: `crates/resources/src/openai_gateway/stream.rs`.
- `GW-CHAT-005` a stream without include_usage carries no usage. Source: `crates/resources/src/openai_gateway/stream.rs`.
- `GW-CHAT-006` SSE responses are text/event-stream and must not be cached. Source: `crates/resources/src/sse.rs`.
- `GW-CHAT-007` a tool call comes back as tool_calls with JSON arguments and finish_reason tool_calls. Source: `crates/server/tests/it/tool_calling/mod.rs`.
- `GW-CHAT-008` streamed tool call deltas join into the same name and JSON arguments. Source: `crates/server/tests/it/tool_calling/mod.rs`.
- `GW-CHAT-009` an assistant tool call and its tool result are accepted and reach the vendor. Source: `crates/server/tests/it/tool_calling/mod.rs`.
- `GW-CHAT-010` tool_choice names a tool or turns tools off. Source: `crates/server/tests/it/tool_calling/mod.rs`.
- `GW-CHAT-011` a strict json_schema response format reaches the vendor and returns matching JSON. Source: `crates/server/tests/it/structured_outputs/mod.rs`.
- `GW-CHAT-012` structured output works over SSE: the deltas join into the same JSON. Source: `crates/server/tests/it/structured_outputs/mod.rs`.
- `GW-CHAT-013` a connection without structured output refuses response_format before any dispatch. Source: `crates/resources/src/capabilities/mod.rs`.
- `GW-CHAT-014` a strict schema without additionalProperties false is refused. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-015` a response format name outside the allowed characters is refused. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-016` max_tokens of zero is refused and names the parameter. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-017` max_tokens above the deployment limit is refused and names the parameter. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-018` n other than 1 is refused and names the parameter. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-019` the token cap reaches the vendor and a cut answer has finish_reason length. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-CHAT-020` stop strings are forwarded; more than four are refused. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-021` an empty messages list is refused. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-022` a missing model is refused. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-023` an unknown message role is refused. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `GW-CHAT-024` a tool message that answers no tool call is refused. Source: `crates/resources/src/model/tools.rs`.
- `GW-CHAT-025` temperature outside 0 to 2 and top_p outside 0 to 1 are refused. Source: `crates/resources/src/model/sampling.rs`.
- `GW-CHAT-026` system and user messages both reach the vendor. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-CHAT-027` responses carry the request id and the serving model in x-kurokeep headers. Source: `crates/resources/src/gateway_meta.rs`.
- `GW-CHAT-028` a vendor that hangs up mid-stream yields an in-stream error event, not a clean finish. Source: `crates/resources/src/openai_gateway/stream.rs`.
- `GW-CHAT-029` the caller's gateway key is never sent to the vendor. Source: `crates/resources/src/model/http.rs`.
- `GW-CHAT-030` a model the key has no grant for and a model that does not exist are both 403. Source: `crates/kernel/src/authz.rs`.

## GW-RESP: OpenAI responses

- `GW-RESP-001` JSON response has the responses object shape, the vendor's text and status completed. Source: `crates/server/tests/it/openai_responses/mod.rs`.
- `GW-RESP-002` usage reports input, output and total tokens with both detail objects. Source: `crates/server/tests/it/openai_responses/mod.rs`.
- `GW-RESP-003` SSE runs from response.created to response.completed with named events and rising sequence numbers. Source: `crates/resources/src/responses_gateway/stream.rs`.
- `GW-RESP-004` streamed text deltas join into the text of the completed response. Source: `crates/resources/src/responses_gateway/stream.rs`.
- `GW-RESP-005` a function tool call comes back as a function_call item with JSON arguments. Source: `crates/server/tests/it/openai_responses/mod.rs`.
- `GW-RESP-006` streamed function call arguments join into the arguments of the done event. Source: `crates/resources/src/responses_gateway/stream.rs`.
- `GW-RESP-007` a function_call_output item answers the call in a stateless turn. Source: `crates/server/tests/it/openai_responses/mod.rs`.
- `GW-RESP-008` text.format json_schema returns JSON that fits the schema. Source: `crates/server/tests/it/openai_responses/mod.rs`.
- `GW-RESP-009` an answer cut by max_output_tokens has status incomplete with the reason. Source: `crates/resources/src/responses_gateway/mod.rs`.
- `GW-RESP-010` max_output_tokens of zero is refused and names the parameter. Source: `crates/resources/src/responses_gateway/parse.rs`.
- `GW-RESP-011` metadata with more than 16 entries is refused; 16 are echoed. Source: `crates/resources/src/responses_gateway/parse.rs`.
- `GW-RESP-012` a tool type other than function is refused. Source: `crates/resources/src/responses_gateway/parse.rs`.
- `GW-RESP-013` instructions reach the vendor as the system message. Source: `crates/resources/src/responses_gateway/mod.rs`.
- `GW-RESP-014` a stored response can be read back by its owner. Source: `crates/resources/src/responses_gateway/store.rs`.
- `GW-RESP-015` store false keeps nothing: the id answers 404. Source: `crates/resources/src/responses_gateway/store.rs`.
- `GW-RESP-016` store true is refused with 403 when the app does not store conversations. Source: `crates/resources/src/responses_gateway/store.rs`.
- `GW-RESP-017` previous_response_id sends the earlier turns to the vendor. Source: `crates/resources/src/responses_gateway/chain.rs`.
- `GW-RESP-018` an unknown previous_response_id is 404 and a malformed one is 400. Source: `crates/server/tests/it/openai_responses/mod.rs`.
- `GW-RESP-019` another person's key on the same app cannot read or chain a stored response. Source: `crates/resources/src/responses_gateway/store.rs`.
- `GW-RESP-020` a deleted response answers 404 to reads and to a second delete. Source: `crates/resources/src/responses_gateway/store.rs`.
- `GW-RESP-021` stored text is redacted: a social security number is not read back. Source: `crates/resources/src/responses_gateway/store.rs`.
- `GW-RESP-022` a vendor that hangs up mid-stream ends the stream with response.failed. Source: `crates/resources/src/responses_gateway/stream.rs`.
- `GW-RESP-023` switching storage off ends every stored response for good: on again, the id is 404 to reads and chains. Source: `crates/resources/src/responses_gateway/store.rs`.
- `GW-RESP-024` a call that was running when storage was switched off fails to store, even if it is on again. Source: `crates/resources/src/responses_gateway/store.rs`.
- `GW-RESP-025` with storage off a stored response cannot be read but can still be deleted. Source: `crates/resources/src/responses_gateway/mod.rs`.

## GW-EMB: Embeddings

- `GW-EMB-001` one string gives one vector of the configured size with the vendor's values. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-EMB-002` a list gives one vector per input in input order, whatever order the vendor used. Source: `crates/resources/src/embed.rs`.
- `GW-EMB-003` usage reports the vendor's prompt tokens. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-EMB-004` encoding_format base64 packs the same vector as little-endian floats. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-EMB-005` an unknown encoding_format is refused and names the parameter. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-EMB-006` an empty list and a list over the item limit are refused and name input. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-EMB-007` dimensions must match the configured size. Source: `crates/resources/src/capabilities/mod.rs`.
- `GW-EMB-008` a key without the model.embed scope is refused before any dispatch. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-EMB-009` a resource that only generates cannot embed. Source: `crates/kernel/src/authz.rs`.
- `GW-EMB-010` a vendor error becomes 502 upstream_failed. Source: `crates/resources/src/embed.rs`.
- `GW-EMB-011` a vector of the wrong size from the vendor is refused, not passed on. Source: `crates/resources/src/model/openai.rs`.
- `GW-EMB-012` an embedding repeated under one idempotency key reaches the vendor once. Source: `crates/resources/src/embed.rs`.

## GW-MODELS: Models list

- `GW-MODELS-001` the list holds exactly the granted resource, in the OpenAI model shape. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-MODELS-002` one granted model can be read by id. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-MODELS-003` unknown and ungranted ids give the same 404. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-MODELS-004` a key without a model scope sees an empty list. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-MODELS-005` a granted route is listed with its strategy and owner kurokeep-route. Source: `crates/resources/src/routing/runtime.rs`.
- `GW-MODELS-006` a disabled resource leaves the list. Source: `crates/resources/src/openai_gateway/mod.rs`.
- `GW-MODELS-007` the list needs a key. Source: `crates/access/src/api_key_auth.rs`.

## GW-ANTH: Anthropic messages

- `GW-ANTH-001` JSON message has the Anthropic object shape, the vendor's text and stop_reason end_turn. Source: `crates/resources/src/anthropic_gateway/mod.rs`.
- `GW-ANTH-002` usage reports the vendor's input and output tokens. Source: `crates/resources/src/anthropic_gateway/mod.rs`.
- `GW-ANTH-003` SSE sends the named events in protocol order. Source: `crates/resources/src/anthropic_gateway/stream.rs`.
- `GW-ANTH-004` streamed text deltas join into the text; message_delta has stop_reason and output tokens. Source: `crates/resources/src/anthropic_gateway/stream.rs`.
- `GW-ANTH-005` the key is accepted in x-api-key and in Authorization Bearer. Source: `crates/access/src/api_key_auth.rs`.
- `GW-ANTH-006` two different keys in the two headers are refused; the same key twice is accepted. Source: `crates/access/src/api_key_auth.rs`.
- `GW-ANTH-007` a missing key and a wrong key are 401 in the Anthropic error envelope. Source: `crates/access/src/api_key_auth.rs`.
- `GW-ANTH-008` tool use comes back as a tool_use block with an input object. Source: `crates/server/tests/it/anthropic_messages.rs`.
- `GW-ANTH-009` streamed input_json_delta parts join into the tool input. Source: `crates/resources/src/anthropic_gateway/stream.rs`.
- `GW-ANTH-010` a tool_result turn is accepted and reaches the vendor. Source: `crates/server/tests/it/anthropic_messages.rs`.
- `GW-ANTH-011` the system prompt reaches the vendor. Source: `crates/resources/src/anthropic_gateway/mod.rs`.
- `GW-ANTH-012` max_tokens is required and must be at least 1. Source: `crates/resources/src/anthropic_gateway/parse.rs`.
- `GW-ANTH-013` only anthropic-version 2023-06-01 is accepted; the header may be absent. Source: `crates/resources/src/anthropic_gateway/parse.rs`.
- `GW-ANTH-014` an empty messages list and a system role inside messages are refused. Source: `crates/resources/src/anthropic_gateway/parse.rs`.
- `GW-ANTH-015` a cut answer has stop_reason max_tokens. Source: `crates/resources/src/anthropic_gateway/mod.rs`.
- `GW-ANTH-016` count_tokens returns a positive input_tokens without a vendor call. Source: `crates/resources/src/anthropic_gateway/count_tokens.rs`.
- `GW-ANTH-017` a key without the model.generate scope gets 403 permission_error. Source: `crates/resources/src/anthropic_gateway/mod.rs`.
- `GW-ANTH-018` a vendor error becomes 502 api_error in the Anthropic envelope. Source: `crates/resources/src/anthropic_gateway/mod.rs`.
- `GW-ANTH-019` a vendor that hangs up mid-stream yields an error event and no message_stop. Source: `crates/resources/src/anthropic_gateway/stream.rs`.
- `GW-ANTH-020` the Anthropic surface also serves an OpenAI-compatible model. Source: `crates/server/tests/it/anthropic_messages.rs`.
- `GW-ANTH-021` the OpenAI surface also serves an Anthropic model. Source: `crates/resources/src/gateway_dispatch.rs`.
- `GW-ANTH-022` a message repeated under one idempotency key reaches the vendor once. Source: `crates/resources/src/anthropic_gateway/mod.rs`.

## AUTH: Key auth, scopes and sign-in

- `AUTH-001` a request without a key is 401 invalid_api_key. Source: `crates/access/src/api_key_auth.rs`.
- `AUTH-002` a key with the right prefix and a wrong secret is 401. Source: `crates/access/src/api_key_auth.rs`.
- `AUTH-003` tokens that are not gateway keys are 401. Source: `crates/access/src/api_key_auth.rs`.
- `AUTH-004` a revoked key stops working on the next call with code api_key_revoked. Source: `crates/access/src/api_key_auth.rs`.
- `AUTH-005` a key of a disabled app is 403 app_disabled and works again once enabled. Source: `crates/access/src/api_key_auth.rs`.
- `AUTH-006` a key of one app is refused on another app's origin with origin_mismatch. Source: `crates/access/src/api_key_auth.rs`.
- `AUTH-007` a key works on its own app's origin. Source: `crates/access/src/api_key_auth.rs`.
- `AUTH-008` the preview origin serves no gateway: 404 in the OpenAI envelope. Source: `crates/server/src/origin_paths.rs`.
- `AUTH-009` x-api-key is not a credential on the OpenAI surface. Source: `crates/access/src/api_key_auth.rs`.
- `AUTH-010` a key without model.generate is refused on chat and responses before any dispatch. Source: `crates/resources/src/openai_gateway/chat.rs`.
- `AUTH-011` a signed-in operator's cookie is not a gateway credential. Source: `crates/access/src/session.rs`.
- `AUTH-012` a gateway key is not an admin credential. Source: `crates/access/src/operator_bearer.rs`.
- `AUTH-020` sign-in redirects to the issuer with state, nonce and an S256 challenge. Source: `crates/access/src/login.rs`.
- `AUTH-021` return_to must stay on this origin: absolute and scheme-relative targets are refused. Source: `crates/access/src/login.rs`.
- `AUTH-022` a callback with an unknown state signs nobody in, even with a valid binding cookie. Source: `crates/access/src/login.rs`.
- `AUTH-023` a callback works once, and only in the browser that started sign-in. Source: `crates/access/src/login.rs`.
- `AUTH-024` /api/v1/me names the principal, operator right and CSRF token, and is not cached. Source: `crates/access/src/principals.rs`.
- `AUTH-025` admin and session routes are 401 without a session. Source: `crates/access/src/session.rs`.
- `AUTH-026` a signed-in person who is not an operator gets 403 on admin routes. Source: `crates/kernel/src/context.rs`.
- `AUTH-027` a cookie mutation without the CSRF token, or with a wrong one, is 403 csrf_failed. Source: `crates/access/src/session.rs`.
- `AUTH-028` a cookie mutation from another Origin, or with none, is 403 csrf_failed. Source: `crates/access/src/session.rs`.
- `AUTH-029` logout ends the session on the server, not only in the browser. Source: `crates/access/src/login.rs`.
- `AUTH-030` the session cookie is HttpOnly, host-only, for every path, SameSite=Lax, and expires. Source: `crates/access/src/session.rs`.
- `AUTH-031` a session works only on the origin it was made for: console and app cookies do not cross. Source: `crates/access/src/session.rs`.
- `AUTH-032` disabling a person ends their console and app sessions; enabling does not revive them. Source: `crates/access/src/principal_disable.rs`.
- `AUTH-040` an admin.read operator token reads admin data without cookies and names itself in /me. Source: `crates/access/src/operator_bearer.rs`.
- `AUTH-041` an operator token cannot create keys, apps or grants. Source: `crates/access/src/operator_bearer.rs`.
- `AUTH-042` metrics need the metrics.scrape scope. Source: `crates/access/src/operator_bearer.rs`.
- `AUTH-043` a revoked operator token is 401 on the next call. Source: `crates/access/src/operator_tokens.rs`.
- `AUTH-044` a session cookie and a bearer token together are refused. Source: `crates/access/src/session.rs`.
- `AUTH-045` operator tokens need at least one scope and are listed without their secret. Source: `crates/access/src/operator_tokens.rs`.

## GRANT: Grants

- `GRANT-001` a call without the person's app grant is 403 and works once granted. Source: `crates/kernel/src/authz.rs`.
- `GRANT-002` a call without the app's resource grant is 403 and works once granted. Source: `crates/kernel/src/authz.rs`.
- `GRANT-003` a call without the person's resource grant is 403 and works once granted. Source: `crates/kernel/src/authz.rs`.
- `GRANT-004` deleting a grant denies the very next call of a key that was working. Source: `crates/access/src/admin_grants.rs`.
- `GRANT-005` creating a grant is 201 the first time and 200 with created false after that. Source: `crates/access/src/admin_grants.rs`.
- `GRANT-006` deleting a grant is 204, and 404 when it does not exist. Source: `crates/access/src/admin_grants.rs`.
- `GRANT-007` a grant with a field its type does not use, or an unknown operation, is 422. Source: `crates/access/src/grant_spec.rs`.
- `GRANT-008` a grant on a resource that does not exist is 404. Source: `crates/access/src/admin_grants.rs`.
- `GRANT-009` grants are listed by type. Source: `crates/access/src/admin_grants.rs`.
- `GRANT-010` app and resource access through a group works and ends with the membership. Source: `crates/access/src/admin_groups.rs`.
- `GRANT-011` a grant for one operation is created but does not allow another. Source: `crates/kernel/src/authz.rs`.
- `GRANT-012` mcp.call cannot be granted on a model resource, to an app, a person or a group. Source: `crates/access/src/grant_spec.rs`.

## LIMIT: Rate limits

- `LIMIT-001` the request over the RPM limit is 429 with Retry-After and never reaches the vendor. Source: `crates/access/src/api_key_auth.rs`.
- `LIMIT-002` responses count down x-ratelimit-remaining-requests; the 429 shows 0 and a request id. Source: `crates/resources/src/gateway_meta.rs`.
- `LIMIT-003` RPM is per key: a second key of the same app is not affected. Source: `crates/access/src/api_key_auth.rs`.
- `LIMIT-004` RPM covers every gateway surface with one counter, each in its own error envelope. Source: `crates/access/src/api_key_auth.rs`.
- `LIMIT-005` a key without an RPM limit sends no rate limit headers. Source: `crates/resources/src/gateway_meta.rs`.
- `LIMIT-006` a request whose estimate alone is over the TPM limit is 400 and names max_tokens. Source: `crates/server/tests/it/usage_quotas.rs`.
- `LIMIT-007` the request that would pass the TPM limit within the minute is 429 with Retry-After. Source: `crates/server/tests/it/usage_quotas.rs`.
- `LIMIT-008` replaying an idempotency key does not use TPM allowance. Source: `crates/server/tests/it/usage_quotas.rs`.
- `LIMIT-009` limits below 1 are refused when a key is created. Source: `crates/access/src/api_keys.rs`.

## SPEND: Monthly spend ceilings

- `SPEND-001` an app without a budget cannot spend: 429 before any dispatch. Source: `crates/resources/src/paid/admission.rs`.
- `SPEND-002` a call whose estimate is over the app's token limit is refused; a smaller one passes. Source: `crates/resources/tests/it/paid_limits.rs`.
- `SPEND-003` settled tokens never pass the app's monthly token limit. Source: `crates/resources/tests/it/paid_limits.rs`.
- `SPEND-004` settled cost never passes the app's monthly cost limit. Source: `crates/resources/tests/it/paid_limits.rs`.
- `SPEND-005` a key's own monthly budget stops that key and not its neighbour. Source: `crates/resources/src/paid/admission.rs`.
- `SPEND-006` a key with a budget of zero cannot make a priced call. Source: `crates/access/src/api_keys.rs`.
- `SPEND-007` one person's ceiling inside an app stops that person only. Source: `crates/server/tests/it/usage_quotas.rs`.
- `SPEND-008` raising the app's budget lets the next call through. Source: `crates/resources/src/admin_ledger.rs`.
- `SPEND-009` a budget reads back as written with a monthly UTC period; none is 404. Source: `crates/resources/src/admin_ledger.rs`.
- `SPEND-010` negative limits and zero concurrency are 422; an unknown app is 404. Source: `crates/resources/src/admin_ledger.rs`.

## LEDGER: Ledger holds and settlement

- `LEDGER-001` a served call settles once with the vendor's tokens and the exact price. Source: `crates/resources/src/ledger.rs`.
- `LEDGER-002` a streamed call settles the same way. Source: `crates/resources/src/ledger.rs`.
- `LEDGER-003` after settlement the app's usage shows the actual spend and no open hold. Source: `crates/resources/src/admin_ledger.rs`.
- `LEDGER-004` the same idempotency key and body returns the original request id and charges once. Source: `crates/resources/src/paid.rs`.
- `LEDGER-005` the same idempotency key with another body is 409 and does not dispatch. Source: `crates/resources/src/accounting/mod.rs`.
- `LEDGER-006` idempotency keys older than a day or from the future are refused as key_expired. Source: `crates/resources/src/accounting/mod.rs`.
- `LEDGER-007` a malformed idempotency key is 400, not ignored. Source: `crates/resources/src/accounting/mod.rs`.
- `LEDGER-008` two simultaneous calls with one idempotency key reach the vendor once. Source: `crates/resources/src/paid.rs`.
- `LEDGER-009` idempotency keys are scoped to the person: another person's equal key is a new call. Source: `crates/resources/src/accounting/mod.rs`.
- `LEDGER-010` a vendor that cannot be reached costs nothing: released_no_charge. Source: `crates/resources/tests/it/paid_failures.rs`.
- `LEDGER-011` a vendor 500 leaves the hold unresolved and counted against the allowance. Source: `crates/resources/tests/it/paid_failures.rs`.
- `LEDGER-012` a vendor slower than the resource timeout gives 502 and an unresolved hold. Source: `crates/resources/tests/it/paid_failures.rs`.
- `LEDGER-013` a stream cut by the vendor leaves the hold unresolved. Source: `crates/resources/tests/it/paid_failures.rs`.
- `LEDGER-014` an answer without usage is delivered and held as unresolved with reason no_usage. Source: `crates/server/tests/it/usage_unreported.rs`.
- `LEDGER-015` retrying a failed call under its idempotency key does not dispatch again. Source: `crates/resources/src/paid.rs`.
- `LEDGER-016` reconciling as settled prices the stated tokens and clears the hold. Source: `crates/resources/src/admin_ledger.rs`.
- `LEDGER-017` reconciling as released_no_charge clears the hold and charges nothing. Source: `crates/resources/src/admin_ledger.rs`.
- `LEDGER-018` only an unresolved operation can be reconciled; a second try is 409. Source: `crates/resources/src/admin_ledger.rs`.
- `LEDGER-019` reconcile needs a reason, both token counts to settle, and none to release. Source: `crates/resources/src/admin_ledger.rs`.
- `LEDGER-020` unresolved operations are listed for the operator. Source: `crates/resources/src/admin_ledger.rs`.
- `LEDGER-021` parallel calls cannot pass the ceiling together: only what fits is dispatched. Source: `crates/resources/tests/it/paid_limits.rs`.
- `LEDGER-022` the app's max_concurrent refuses a second open call with 429 overloaded. Source: `crates/resources/tests/it/paid_limits.rs`.
- `LEDGER-023` a hold is priced at the highest input rate and the highest output rate. Source: `crates/resources/src/accounting/pricing.rs`.
- `LEDGER-024` an unresolved hold keeps the highest rates, and the app's held cost is that price. Source: `crates/resources/src/accounting/pricing.rs`.
- `LEDGER-025` cache reads, cache writes and reasoning settle at their own rates. Source: `crates/resources/src/accounting/pricing.rs`.
- `LEDGER-026` a vendor that reports more cached or reasoning tokens than it billed is clamped to the totals. Source: `crates/resources/src/accounting/pricing.rs`.
- `LEDGER-027` a price is rounded up once for the whole call, not once per kind of token. Source: `crates/resources/src/accounting/pricing.rs`.
- `LEDGER-028` a kind of token without its own rate settles at the plain input or output rate. Source: `crates/resources/src/accounting/pricing.rs`.

## ROUTE: Routing and failover

- `ROUTE-001` a healthy primary serves; the body names the route and the headers name the target. Source: `crates/server/tests/it/mcp_and_routing/mod.rs`.
- `ROUTE-002` when the primary cannot be reached the same request is served by the backup. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-003` failover works for a streamed request before any output. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-004` after failover the failed attempt is released and only the backup is charged. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-005` replaying an idempotency key after failover does not call the backup again. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-006` a vendor 500 may have cost money, so the same request is not retried on the backup. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-007` three vendor 500s in a row open the breaker and the next request goes to the backup. Source: `crates/server/tests/it/circuit_breaker_probes.rs`.
- `ROUTE-008` vendor 429s count as faults and open the breaker too. Source: `crates/resources/src/model/http.rs`.
- `ROUTE-009` a vendor 400 is the request's fault and never opens the breaker. Source: `crates/resources/src/model/http.rs`.
- `ROUTE-010` the routes list shows each target's breaker state and failure count. Source: `crates/resources/src/routing/health.rs`.
- `ROUTE-011` malformed vendor output before the first token is a 502, not a broken stream. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-012` a stream that breaks after output is not restarted on the backup. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-013` a primary on a disabled connection is passed over. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-014` a primary that cannot do structured output is passed over for one that can. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-015` failover crosses protocols: an Anthropic backup answers an OpenAI request. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-016` when no target can be reached the caller gets one 502 and is not charged. Source: `crates/resources/src/gateway_dispatch.rs`.
- `ROUTE-017` weighted routing uses every healthy target. Source: `crates/resources/src/routing/runtime.rs`.
- `ROUTE-018` lowest_latency tries each target once and then stays with the fast one. Source: `crates/resources/src/routing/runtime.rs`.
- `ROUTE-019` a target the caller has no grant for is never used, and alone it is 403. Source: `crates/resources/src/routing/runtime.rs`.
- `ROUTE-020` a route bound to another app and a disabled route are both 403. Source: `crates/resources/src/routing/runtime.rs`.
- `ROUTE-021` unknown, repeated and missing targets are 422 on the failing target. Source: `crates/resources/src/routing/mod.rs`.
- `ROUTE-022` a route cannot take the id of a resource, nor a resource the id of a route. Source: `crates/resources/src/routing/admin.rs`.
- `ROUTE-023` a deleted route stops resolving and a second delete is 404. Source: `crates/resources/src/routing/admin.rs`.

## GUARD: Guardrails

- `GUARD-001` input redaction replaces a social security number before the vendor sees it. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `GUARD-002` a card number that passes the Luhn check is redacted. Source: `crates/resources/src/guardrails/patterns.rs`.
- `GUARD-003` a digit run that fails the Luhn check is left as it is. Source: `crates/resources/src/guardrails/patterns.rs`.
- `GUARD-004` email, phone and secret key detectors each redact with their own tag. Source: `crates/resources/src/guardrails/patterns.rs`.
- `GUARD-005` a detector that is not in the policy changes nothing. Source: `crates/resources/src/guardrails/engine/evaluate.rs`.
- `GUARD-006` a blocked input is 400 content_filter, reaches no vendor and costs nothing. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `GUARD-007` known prompt injection phrases are blocked in any case; plain text passes. Source: `crates/resources/src/guardrails/patterns.rs`.
- `GUARD-008` a custom pattern redacts with its own replacement text. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `GUARD-009` a custom pattern can block. Source: `crates/resources/src/guardrails/engine/evaluate.rs`.
- `GUARD-010` a pattern that does not compile is 422 and names the rule. Source: `crates/resources/src/guardrails/admin.rs`.
- `GUARD-011` output redaction changes what the caller receives, not what the vendor was sent. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `GUARD-012` output redaction holds across stream chunks: no part of the match leaks. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `GUARD-013` a blocked streamed output ends with finish_reason content_filter and leaks nothing of the match. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `GUARD-014` a blocked output on the JSON surface is 400 content_filter. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `GUARD-015` the audit action records the hit and changes nothing. Source: `crates/resources/src/guardrails/engine/evaluate.rs`.
- `GUARD-016` policies cover the Anthropic, responses and embeddings surfaces too. Source: `crates/resources/src/gateway_dispatch.rs`.
- `GUARD-017` a policy of one app does not touch another app. Source: `crates/resources/src/guardrails/engine/evaluate.rs`.
- `GUARD-018` evaluate is a dry run: it reports the result and stores no hit. Source: `crates/resources/src/guardrails/admin.rs`.
- `GUARD-019` reaching the hit limit locks the caller out, benign text included, until the lock is cleared. Source: `crates/resources/src/guardrails/hits.rs`.
- `GUARD-020` a disabled policy does nothing; a deleted one is gone and a second delete is 404. Source: `crates/resources/src/guardrails/admin.rs`.
- `GUARD-021` a rewrite by one policy is scanned again by the next, so a number it creates is caught. Source: `crates/resources/src/guardrails/engine/evaluate.rs`.
- `GUARD-022` text that redaction grows past 2 MiB is blocked, not passed on or cut. Source: `crates/resources/src/guardrails/engine/evaluate.rs`.
- `GUARD-023` a phrase split over two system messages of a responses call is refused; audit only records it. Source: `crates/resources/src/guardrails/runtime.rs`.

## PROMPT: Prompts

- `PROMPT-001` a new prompt is version 1; a duplicate id is 409. Source: `crates/resources/src/prompts/admin.rs`.
- `PROMPT-002` a revision adds a version and keeps the old one renderable. Source: `crates/resources/src/prompts/admin.rs`.
- `PROMPT-003` a missing required variable is 422 and names it. Source: `crates/resources/src/prompts/template.rs`.
- `PROMPT-004` an object is not a variable value. Source: `crates/resources/src/prompts/template.rs`.
- `PROMPT-005` variable text is inserted as data: template syntax inside it is not expanded. Source: `crates/resources/src/prompts/template.rs`.
- `PROMPT-006` an unclosed placeholder and a prompt without any template are 422. Source: `crates/resources/src/prompts/template.rs`.
- `PROMPT-007` a gateway call can use a prompt version by id; the vendor gets the rendered text. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `PROMPT-008` the x-kurokeep-prompt header binds id@version. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `PROMPT-009` the prompt's default model and token cap apply when the call names none. Source: `crates/server/tests/it/guardrails_and_prompts/mod.rs`.
- `PROMPT-010` another app's prompt, an unknown prompt and an unknown version are 404 before dispatch. Source: `crates/resources/src/prompts/runtime.rs`.
- `PROMPT-011` the app API lists the app's prompts and renders them. Source: `crates/resources/src/prompts/runtime.rs`.
- `PROMPT-012` a disabled prompt cannot be used; a deleted one is 404. Source: `crates/resources/src/prompts/admin.rs`.
- `PROMPT-013` messages in the call follow the prompt's own. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `PROMPT-014` the system and user templates share one size limit when rendered. Source: `crates/resources/src/prompts/template.rs`.

## THREAD: Threads

- `THREAD-001` a new thread reads back, is listed, and has no messages. Source: `crates/server/tests/it/conversation_threads/lifecycle.rs`.
- `THREAD-002` a turn streams start, deltas and done, and stores both messages in order. Source: `crates/server/tests/it/conversation_threads/mod.rs`.
- `THREAD-003` the next turn sends the system prompt and the earlier messages to the vendor. Source: `crates/server/tests/it/conversation_threads/mod.rs`.
- `THREAD-004` titles, system prompts and messages are redacted at rest without any policy. Source: `crates/resources/src/threads/store.rs`.
- `THREAD-005` another person on the same app cannot list, read, write or delete the thread. Source: `crates/server/tests/it/conversation_threads/lifecycle.rs`.
- `THREAD-006` a turn needs an idempotency key and text. Source: `crates/resources/src/threads/turn.rs`.
- `THREAD-007` replaying a turn's idempotency key adds no message and no vendor call. Source: `crates/server/tests/it/conversation_threads/mod.rs`.
- `THREAD-008` a thread can be renamed; an empty change is 422. Source: `crates/resources/src/threads/mod.rs`.
- `THREAD-009` a deleted thread is 404 to a read and to a second delete. Source: `crates/resources/src/threads/mod.rs`.
- `THREAD-010` with conversation storage off every thread call is 403, and works again when it is on. Source: `crates/server/tests/it/conversation_threads/mod.rs`.
- `THREAD-011` threads need a session, and a mutation needs the CSRF token. Source: `crates/access/src/session.rs`.
- `THREAD-012` a person can keep 100 threads in one app; the next is 409 until one is deleted. Source: `crates/resources/src/threads/mod.rs`.
- `THREAD-013` a thread holds 200 messages; the next turn is 409 and reaches no vendor. Source: `crates/resources/src/threads/store.rs`.
- `THREAD-014` a system prompt may have 16,000 characters, or the model input limit when that is lower. Source: `crates/resources/src/threads/mod.rs`.
- `THREAD-015` a turn that was running when storage was switched off is not stored, even if it is on again. Source: `crates/resources/src/threads/store.rs`.
- `THREAD-016` with storage off a person can still delete one thread or all of them. Source: `crates/resources/src/threads/mod.rs`.

## MCP: MCP

- `MCP-001` initialize answers revision 2025-03-26, names the server and its capabilities. Source: `crates/server/tests/it/mcp_and_routing/protocol.rs`.
- `MCP-002` a notification is 202 without a body; ping answers an empty result. Source: `crates/server/tests/it/mcp_and_routing/protocol.rs`.
- `MCP-003` tools/list names each granted model as a tool with an input schema that requires prompt. Source: `crates/resources/src/mcp/tools.rs`.
- `MCP-004` tools/call on a model returns the vendor's text and usage, and settles in the ledger. Source: `crates/resources/src/mcp/model_tool.rs`.
- `MCP-005` a tool call without its required argument is -32602 and does not dispatch. Source: `crates/resources/src/mcp/model_tool.rs`.
- `MCP-006` a tool the key has no grant for is -32002 and is not listed. Source: `crates/server/tests/it/mcp_and_routing/protocol.rs`.
- `MCP-007` a key without model.generate sees no model tool and cannot call one. Source: `crates/resources/src/mcp/model_tool.rs`.
- `MCP-008` a vendor failure is a tool result with isError true, not a protocol error. Source: `crates/resources/src/mcp/model_tool.rs`.
- `MCP-009` an unknown method is -32601 and an invalid request object is -32600. Source: `crates/resources/src/mcp/wire.rs`.
- `MCP-010` a body that is not JSON is -32700. Source: `crates/resources/src/mcp/wire.rs`.
- `MCP-011` a missing key is HTTP 401 with JSON-RPC error -32001. Source: `crates/server/tests/it/mcp_and_routing/protocol.rs`.
- `MCP-012` a request from a foreign Origin is 403 without a body; this origin and no Origin pass. Source: `crates/access/src/api_key_auth.rs`.
- `MCP-013` the preview origin serves no MCP: 404. Source: `crates/server/src/origin_paths.rs`.
- `MCP-014` prompts are listed and rendered through prompts/get. Source: `crates/server/tests/it/mcp_and_routing/protocol.rs`.
- `MCP-015` resources/list and resources/read describe granted models only. Source: `crates/resources/src/mcp/tools.rs`.
- `MCP-016` 2026-07-28 server/discover lists both supported revisions. Source: `crates/server/tests/it/mcp_and_routing/modern.rs`.
- `MCP-017` 2026-07-28 tools/list and tools/call work without a handshake. Source: `crates/server/tests/it/mcp_and_routing/modern.rs`.
- `MCP-018` a mirrored header that disagrees with the body is 400 -32020 and does not dispatch. Source: `crates/server/tests/it/mcp_and_routing/modern.rs`.
- `MCP-019` an unsupported protocol revision is 400 -32022 and lists the supported ones. Source: `crates/server/tests/it/mcp_and_routing/modern.rs`.
- `MCP-020` guardrails cover tool calls: a blocked input is an error result and reaches no vendor. Source: `crates/resources/src/mcp/model_tool.rs`.

## ADMIN: Admin API

- `ADMIN-001` a key's token is shown once, at creation; the list has the prefix and limits only. Source: `crates/access/src/api_keys.rs`.
- `ADMIN-002` a key without scopes given gets model.generate and model.embed. Source: `crates/access/src/api_keys.rs`.
- `ADMIN-003` revoking is idempotent; a revoked key leaves the default list but not the full one. Source: `crates/access/src/api_keys.rs`.
- `ADMIN-004` a key needs a scope, a known scope, and an app that exists. Source: `crates/access/src/api_keys.rs`.
- `ADMIN-005` an app id is unique and well formed; changing an unknown app is 404. Source: `crates/access/src/admin_apps.rs`.
- `ADMIN-006` a connection to a private address needs allow_private_network, and the metadata address is refused even with it. Source: `crates/resources/src/admin_connections.rs`.
- `ADMIN-007` a connection test reports ok for a live vendor and not ok, still 200, for a dead one. Source: `crates/resources/src/connection/probe.rs`.
- `ADMIN-008` a duplicate resource id is 409 and an unknown config field is 422. Source: `crates/resources/src/admin_resources.rs`.
- `ADMIN-009` a resource on an unknown connection, or without a price where one is needed, is 422. Source: `crates/resources/src/connection/mod.rs`.
- `ADMIN-010` a revision is compare-and-set, and the next call uses it. Source: `crates/resources/src/admin_resources.rs`.
- `ADMIN-011` disabling a resource denies the next call. Source: `crates/resources/src/admin_resources.rs`.
- `ADMIN-012` the usage breakdown counts an app's requests, tokens and cost by key and model. Source: `crates/resources/src/metrics/breakdown.rs`.
- `ADMIN-013` the request list filters by app and shows outcome and key prefix, never the prompt. Source: `crates/resources/src/admin_ledger.rs`.
- `ADMIN-014` request detail shows the attempt; a malformed id is 400 and an unknown one 404. Source: `crates/resources/src/admin_request_detail.rs`.
- `ADMIN-015` the overview has unresolved, guardrail, gateway, app and traffic sections. Source: `crates/resources/src/admin_overview.rs`.
- `ADMIN-016` metrics are Prometheus text, and a settled call raises the cost counter. Source: `crates/resources/src/metrics.rs`.
- `ADMIN-017` creating and revoking a key are audited with actor and target, without the token. Source: `crates/access/src/api_keys.rs`.
- `ADMIN-018` a refused change is audited as refused. Source: `crates/resources/src/admin_resources.rs`.
- `ADMIN-019` audit pages do not overlap, and bad filters are 422. Source: `crates/access/src/admin_audit.rs`.
- `ADMIN-020` the audit export is CSV with a header row; more than 90 days is 422. Source: `crates/access/src/admin_audit.rs`.
- `ADMIN-021` link-local, metadata, multicast, reserved and tunnelled addresses are refused even when private networks are allowed. Source: `crates/egress/src/lib.rs`.
- `ADMIN-022` a connection URL needs https to send a credential or to leave the private network, and carries no userinfo, query or fragment. Source: `crates/egress/src/lib.rs`.

## REL: Release hosting

- `REL-001` a valid archive is stored as validated and is not live. Source: `crates/releases/src/upload.rs`.
- `REL-002` a file whose digest does not match the manifest is refused, recorded as rejected, and cannot go live. Source: `scripts/e2e/checks_releases.py`.
- `REL-003` a manifest for another app, a wrong base or a missing entry is refused. Source: `crates/releases/src/manifest.rs`.
- `REL-004` path traversal and files the manifest does not list are refused. Source: `crates/releases/src/archive.rs`.
- `REL-005` bytes that are not an archive are refused. Source: `crates/releases/src/archive.rs`.
- `REL-006` a release id can be used once per app. Source: `crates/releases/src/stage.rs`.
- `REL-007` activation is compare-and-set: it raises the version, and a stale version is 409. Source: `crates/releases/src/admin.rs`.
- `REL-008` rollback is activating the older release, and the version still goes up. Source: `crates/releases/src/admin.rs`.
- `REL-009` an unknown release cannot be activated: 404. Source: `crates/releases/src/admin.rs`.
- `REL-010` the active release cannot be retired; a retired one cannot be activated. Source: `crates/releases/src/admin.rs`.
- `REL-011` only a publisher of the app may upload and activate. Source: `crates/releases/src/upload.rs`.
- `REL-012` upload and activation are audited, refusals included. Source: `crates/releases/src/admin.rs`.
- `REL-013` the app origin serves the active release, and activation and rollback switch it at once. Source: `scripts/e2e/checks_releases.py`.
- `REL-014` release-pinned files keep serving after a later activation and are immutable. Source: `crates/releases/src/app_origin.rs`.
- `REL-015` a staged release that was never activated is not served on the app origin. Source: `crates/releases/src/app_origin.rs`.
- `REL-016` files are served only under their release or a listed stable path; traversal, the manifest and unknown files are 404. Source: `crates/releases/src/routing.rs`.
- `REL-017` with spa_fallback an extensionless path serves the entry; a missing asset is still 404. Source: `crates/releases/src/routing.rs`.
- `REL-018` a listed stable path is served at the root, and a repeat request with its ETag is 304 without a body. Source: `crates/releases/src/files.rs`.
- `REL-019` a protected app sends documents to sign-in, answers 401 to other requests, and serves people with access. Source: `crates/releases/src/app_origin.rs`.
- `REL-020` a protected app refuses subresource requests from another site or a sibling, even with a session. Source: `crates/releases/src/app_origin.rs`.
- `REL-021` an operator gets a 60 second preview link on a host derived from its token; others get none. Source: `crates/releases/src/preview.rs`.
- `REL-022` a link opened in a tab works once and gives a 30 minute cookie that shows the staged release. Source: `crates/releases/src/preview.rs`.
- `REL-023` a link opened in a frame gives a partitioned cookie that works in a frame and not in a tab. Source: `crates/releases/src/preview.rs`.
- `REL-024` a preview link and its cookie work only on their own host, and only from a browser navigation. Source: `crates/releases/src/preview.rs`.
- `REL-025` a preview host serves no platform route, and retiring the release ends its previews. Source: `crates/releases/src/preview.rs`.

## HTTP: HTTP hygiene

- `HTTP-001` two different Content-Length headers are refused and the connection closes. Source: `crates/server/src/main.rs`. **Provisional:** the HTTP library behind this file decides the exact status; Kurokeep's own source does not state it.
- `HTTP-002` with Content-Length and chunked together the bytes never turn into a second request. Source: `crates/server/src/main.rs`. **Provisional:** the HTTP library behind this file decides the exact status; Kurokeep's own source does not state it.
- `HTTP-003` a Transfer-Encoding that does not end in chunked is refused. Source: `crates/server/src/main.rs`. **Provisional:** the HTTP library behind this file decides the exact status; Kurokeep's own source does not state it.
- `HTTP-004` a space before the colon of a header name is refused. Source: `crates/server/src/main.rs`. **Provisional:** the HTTP library behind this file decides the exact status; Kurokeep's own source does not state it.
- `HTTP-005` a folded header line is refused. Source: `crates/server/src/main.rs`. **Provisional:** the HTTP library behind this file decides the exact status; Kurokeep's own source does not state it.
- `HTTP-006` a negative, signed or non-numeric Content-Length is refused. Source: `crates/server/src/main.rs`. **Provisional:** the HTTP library behind this file decides the exact status; Kurokeep's own source does not state it.
- `HTTP-007` a malformed chunk size never becomes a served request. Source: `crates/server/src/main.rs`. **Provisional:** the HTTP library behind this file decides the exact status; Kurokeep's own source does not state it.
- `HTTP-008` a request without Host, or with two, is refused. Source: `crates/kernel/src/context.rs`. **Provisional:** source answers 421 for both; 400 is accepted because the HTTP standard asks for it.
- `HTTP-009` an oversized header block is refused. Source: `crates/server/src/main.rs`. **Provisional:** the HTTP library behind this file decides the exact status; Kurokeep's own source does not state it.
- `HTTP-010` a gateway body over the limit is 413 payload_too_large and reaches no vendor. Source: `crates/server/src/origin_paths.rs`.
- `HTTP-011` a chunked body has no declared length and is still cut off at the limit. Source: `crates/server/src/origin_paths.rs`.
- `HTTP-012` a body that is not JSON is 400 in each gateway's own envelope. Source: `crates/resources/src/openai_gateway/parse.rs`.
- `HTTP-013` admin bodies that are not JSON, have unknown fields or the wrong content type are 422. Source: `crates/kernel/src/extract.rs`.
- `HTTP-014` an unknown host name is 421 unknown_origin. Source: `crates/kernel/src/context.rs`.
- `HTTP-015` unknown admin and gateway routes are 404 with a JSON body. Source: `crates/releases/src/console.rs`.
- `HTTP-016` a known route with the wrong method is 405. Source: `crates/resources/src/lib.rs`.
- `HTTP-017` admin routes do not exist on the app origin, nor app routes on the management origin. Source: `crates/server/src/origin_paths.rs`.
- `HTTP-018` health and readiness answer 200 on every origin. Source: `crates/server/src/health.rs`.
- `HTTP-019` every response has its own x-mw-request-id, and an error body repeats it. Source: `crates/kernel/src/context.rs`.
- `HTTP-020` management responses set nosniff, deny framing, a content security policy and no referrer. Source: `crates/server/src/management_headers.rs`.
- `HTTP-021` admin errors are not cached. Source: `crates/kernel/src/error.rs`.
- `HTTP-022` responses carry a traceparent: a valid inbound trace id is kept, anything else starts a new trace. Source: `crates/kernel/src/trace_context.rs`.
