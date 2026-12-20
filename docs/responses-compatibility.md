# Responses Compatibility Contract

Operator-owned [upstream LLM profiles](upstream-llm-adapter.md) may select
reviewed backend instruction-placement and native tool-codec operations through
the separately registered `configured-upstream-llm` module. These act after
canonical request validation/admission and before transport signing. They do
not broaden the public request dialect, permissions, replay or accounting.

Optional client metadata is validated by the bounded schema-2
[external preset engine](client-compatibility-presets.md), behind all three
Codex envelope/client-tools/streaming-tool gates. Presets describe allowed
fields, typed values, empty-only dropping, custom declarations, and existing
parser modes. Core message/tool/replay validation and PostgreSQL accounting
remain authoritative. The shipped presets preserve completed assistant status
and empty output-text annotations; ordinary Responses remains unchanged.

> **Authority:** Current bounded Responses and Conversations behavior
> **Boundary:** Unknown fields and unsupported provider-side authority fail closed

Status: limited foundation implemented on current `main`.

See [the detailed normative agentic-client integration contract](../AGENTIC_CLIENT_INTEGRATION.md)
for the versioned Codex client-dialect and client/server-pair rules.

Codex CLI wire compatibility is tracked separately in
[`codex-compatibility.md`](codex-compatibility.md). The pinned Codex CLI 0.147.0
`gpt-5.6-sol` API-key Responses profile has **PARTIAL STREAMING CLIENT-TOOL
ROUND-TRIP SUPPORT AND IS NOT CODEX-COMPATIBLE**. The bounded envelope, exact
Responses-lite client-tool declaration taxonomy, strict tool-event stream, and
one linked replay are implemented behind three independent key/route
capabilities. The capture itself does not authorize Codex tools or broader
provider/client authority.

Responses client selection is versioned and server-side: ordinary traffic
uses `openai-default`, the qualified legacy Codex profile uses
`codex-0.147-responses-v1`, and the structurally captured Codex 0.149 module is
registered default-denied except for exactly one
`codex-0.149-responses-v1 -> local-coding-v1` pair. The structurally
captured Codex 0.162 module (`codex-0.162-responses-v1`, a data-revision
module captured from CLI 0.162.1 whose effective version is the validated
profile DATA revision — packaged default revision `8` — and whose fixture
digest binds the canonical digest of the shipped compatibility policy DATA)
is registered the same way with exactly three pairs:
`codex-0.162-responses-v1 -> local-coding-v1`,
`codex-0.162-responses-v1 -> local-coding-vLLM`, and
`codex-0.162-responses-v1 -> configured-upstream-llm`. A validated
operator profile file (`CODEX_COMPATIBILITY_PROFILE_FILE`, data revision
>= 3) loads with the same installed engine and no rebuild. The registry
binds ONE profile data revision per process (one-shot guarded bootstrap:
same-identity re-initialization is an idempotent no-op, the first
different identity completes the bootstrap, and any later different
identity fails closed), so a process serves exactly the revision it
booted with; stale pins on other revisions fail closed until an explicit
audited migration (`migrate-key-profile` dry-run/apply, see
[`upgrade-runbook.md`](upgrade-runbook.md)). The shipped preset
`codex-0.167.1` (same module ID, DATA revision `16`, canonical identity
digest `cff9f7b56966eb2068fdbeb203fe04ac32890e34524200372c2d3f2a30e566ed`)
additionally activates the bounded versioned declaration-history
lifecycle described below; the packaged default and every unmodified
shipped preset/profile WITHOUT the feature retain the
single-initial-declaration law — the engine selects the mode by the
explicit profile flag, not a revision heuristic, and a future operator
revision may select the known mode without granting any authority or a
general newer-client qualification. Codex 0.149's observed
`tool_search` and `web_search` declarations are transient adapter-managed
candidate facts only. They never set hosted web-search admission, external-tool
fence, pricing, or accounting state. No raw Codex identity/session/workspace
metadata is retained.

The `local-coding-v1` pair is a non-authorizing, Responses-only server
transport. It substitutes a distinct provider-row service Bearer, signs the
exact canonical UTF-8 request bytes with bounded derived HMAC identities when
the route selects signed mode, and accepts only the reviewed single-worker,
process-local inclusive-horizon fail-closed replay contract
(`process_local_inclusive_horizon_fail_closed`). Local Coding tool filtering and
accounting remain independent Gateway-core decisions. The exact pair also
validates the reviewed Codex 0.149 reasoning, local function-call, and
assistant-message SSE lifecycle with strict event order, coordinates, terminal
output, and detailed usage. Version `4` also accepts the source-derived
zero-argument function closure on this exact pair: an eligible top-level
function with an exact empty-parameter schema may go from `output_item.added`
to the matching `output_item.done` with `arguments=""` and no argument delta or
`arguments.done`. Events are forwarded unchanged, and the normal replay,
accounting, and privacy paths remain in force. This remains mocked/state-machine
conformance only: it does not add protected model qualification.

The Codex 0.149 client module also recognizes the source-derived visible
reasoning dialect on its exact Local pair. A reasoning item may have an absent
or null ID, bounded `summary`, and bounded visible `content` containing only
the reviewed text-part types; the gateway never fabricates an ID. An absent or
null `encrypted_content` value is visible state, not encrypted replay. A
nonempty encrypted value remains on the independent ID-bound encrypted-replay
path, and OpenAI/default/0.147 clients retain their existing strict rules.

This document defines the RC2-beta support boundary for Responses API work.
It does not define feature-full RC2 by itself; standalone `/v1/audio/*` and
`POST /v1/embeddings` are implemented separately, while the bounded Realtime
client-secret foundation is implemented and the remaining Realtime
sub-surfaces are tracked separately in
[`rc2-feature-scope.md`](rc2-feature-scope.md).
Current support is deliberately narrow: `POST /v1/responses` with text output,
string input or bounded input item arrays, optional user-message `input_image`
content parts for image input to text output, optional user-message
`input_file` content parts for file input to text output, non-streaming JSON,
typed SSE streaming for stateless requests, bounded non-streaming structured
text output through `text.format`, local/client-side function tools, and
non-streaming local/client-side custom tools. `store=false` remains the default
for create. `store=true` is supported only for non-streaming stored-response
create when the route explicitly enables stored Responses. Retrieve/delete are
ownership-checked proxy calls backed by safe local response-reference metadata.
Non-streaming `previous_response_id` is supported only for locally recorded,
active, same-key provider response references after provider/route compatibility
checks. Input-item listing is supported only for owned locally recorded
provider response references and is proxied without local input-item content
storage. Conversations are supported as owned provider-side state references
through `POST /v1/conversations`, owned metadata-only update, owned
retrieve/delete, owned conversation
item create/list/retrieve/delete proxying, and non-streaming
`POST /v1/responses` with a locally recorded owned `conversation` ID; SLAIF
stores only safe conversation reference metadata and never stores conversation
item content.
`POST /v1/responses/input_tokens` is implemented as a separate
provider-reported count endpoint for the same local input subset.
`POST /v1/responses/compact` is implemented as a bounded non-streaming
text-focused compaction endpoint with explicit endpoint permission, route
capability, endpoint-specific pricing, quota reservation, and provider-usage
finalization. These slices have no hosted tools, MCP/connectors, background
mode, `/v1/files` lifecycle,
audio input, audio output, image generation, file search,
cancel/response-list routes, or multimodal output. SLAIF does not store
compact input, output, or encrypted compaction content.

## Supported Endpoint

### Ordinary text and visible-reasoning streams

After the existing route/key text and streaming checks, ordinary Responses
streams validate message and visible-reasoning lifecycles independently of
Codex tools. A request needs no dummy tool, namespace, special compatibility
header or client impersonation. This also covers an otherwise plain request
made with a key pinned to a Codex module: the incoming request's actual tool
authority remains decisive.

Supported events include `response.created`/`in_progress`, message/reasoning
`output_item.added`/`done`, `content_part.added`/`done`,
`output_text.delta`/`done`, visible `reasoning_part`/`reasoning_text` and
`reasoning_summary_part`/`reasoning_summary_text` boundaries/deltas, and a
usage-backed terminal. Both reasoning-text content-part boundaries and the
older reasoning-part spelling are recognized. The existing minimal delta-only
stream remains supported. This is a bounded text subset, not unrestricted
Responses output compatibility.

Once item lifecycles start, IDs/indexes, part types, supplied sequence numbers,
accumulated text, done snapshots and terminal output must agree. Completed
responses require closed items/parts; a usage-backed `max_output_tokens`
terminal may end a matching partially generated item as incomplete. Tool,
hosted/MCP and unknown semantic item/event/part types remain denied when not
independently authorized. Nonempty encrypted reasoning is not ordinary visible
text and cannot acquire replay authority through this path. No message or
visible-reasoning replay reference is created here. Existing Codex/hosted
validators and their authority gates remain separate.

Ordinary producers may omit `output_index`: item-added order establishes
contiguous positions, and subsequent events must resolve the same known item
ID. Supplied indexes are always checked; null, malformed, conflicting or
ambiguous positions are rejected. A client profile explicitly requiring
indexes keeps that requirement. No inferred field is inserted into forwarded
events. Sparse visible text/reasoning may start a part with its first delta
instead of a part-added event. Its item-done snapshot must close that part with
exactly the accumulated text, and terminal output must match the registered
item order and snapshots. Omitted part indexes resolve only to the unique
open part (or the first sparse delta/next explicit part-added position); multiple
open candidates are ambiguous and rejected. Explicitly opened parts still require their explicit
closure. Missing item completion, unknown IDs, duplicate starts and contradictory
text remain failures. This tolerance grants no tool or opaque-replay authority.

Provider extension attributes are inert, finite JSON data. They are forwarded
unchanged, including repair original-text/edit metadata, rather than being
interpreted as tools, rewritten or stripped. Text consistency checks compare
the emitted text. Reserved tool-authority fields on message/part objects
(such as `server_url`, `call_id` or `arguments`) remain rejected; nested
metadata remains inert data rather than authorization. Both standard
`response.incomplete` and vLLM's `response.completed` spelling retain a
usage-backed `status=incomplete` unchanged. Linguistic correction and
edit-coordinate certification remain the repair provider's responsibility.
Typed ordinary streams bound
deltas to 64 KiB, aggregate text to 1 MiB, an encoded event to 4 MiB, and
items/parts to 64 with bounded integer coordinates. These are transient
validation/resource limits, not model context/output-token settings. No event
payload is added to logs, diagnostics or durable storage.

Usage finalization, quota/rate cleanup, cancellation, terminal delivery and
failure mapping retain their existing owners. The scoped reproduction and
evidence limits are recorded in
[ordinary streaming verification](verification/2026-11-29-ordinary-responses-streaming.md).

### Output-limited streaming terminals

Bounded non-hosted streams accept the canonical `response.incomplete` terminal
with `status=incomplete` and `incomplete_details.reason=max_output_tokens`.
The legacy vLLM `response.completed` event carrying that same incomplete
status/reason is accepted too. The terminal requires bounded, coherent provider
usage and validated output shapes. The gateway preserves partial text and the
original terminal status/reason, settles authoritative usage first, and releases
the terminal only after accounting and eligible replay-reference persistence.
Incomplete tool items never receive replay references. Native codecs retain
their argument and linkage checks; truncated invalid native tool encoding is not
promoted into an executable call.

Missing usage, malformed/foreign/out-of-order terminals, unknown reasons and
accounting failures retain the safe failure path. Hosted web-search settlement
is unchanged. A client may display its own output-limit notice; the gateway
does not rewrite it as successful generation. See the
[Qwen tuning guide](codex-tuning-qwen.md) for output/compaction examples.

The first implemented endpoint is:

- `POST /v1/responses`
- `POST /v1/responses/input_tokens`
- `POST /v1/responses/compact`
- `GET /v1/responses/{response_id}`
- `DELETE /v1/responses/{response_id}`
- `GET /v1/responses/{response_id}/input_items`
- `POST /v1/conversations`
- `POST /v1/conversations/{conversation_id}`
- `GET /v1/conversations/{conversation_id}`
- `DELETE /v1/conversations/{conversation_id}`
- `POST /v1/conversations/{conversation_id}/items`
- `GET /v1/conversations/{conversation_id}/items`
- `GET /v1/conversations/{conversation_id}/items/{item_id}`
- `DELETE /v1/conversations/{conversation_id}/items/{item_id}`

Unsupported Responses routes remain unsupported until separate implementation
and tests add them.

Implemented request fields for the first slice:

- `model`
- `input` as a text string or bounded message/input item array
- `instructions` as optional text
- `max_output_tokens`
- `temperature`
- `top_p`
- bounded `metadata`
- `stream` omitted, `false`, or `true` when the resolved route explicitly
  advertises Responses streaming support
- `store` omitted, `false`, or non-streaming `true` when the resolved route
  explicitly advertises stored Responses support
- `previous_response_id` as a bounded string for non-streaming requests when it
  references a locally known, active, owned, provider-compatible Response
- `conversation` as a bounded string for non-streaming requests when it
  references a locally known, active, owned, provider-compatible Conversation
- `text.format` as plain text, JSON object mode, or bounded JSON schema
  structured output
- `tools` with local function-tool or custom-tool entries only
- `tool_choice` as `none`, `auto`, `required`, a named local function choice,
  or a named local custom choice
- `service_tier` omitted or `auto`
- behind both `codex_request_envelope` gates only: exact
  `include=["reasoning.encrypted_content"]`, boolean `parallel_tool_calls`,
  bounded opaque `prompt_cache_key`, bounded `reasoning.effort` plus optional
  `reasoning.context="all_turns"`, `text.verbosity` as `low|medium|high`, and a
  bounded conservative `id` on otherwise-supported message items

The Codex request-envelope gates are independent and default-deny. The
authenticated key's sanitized `responses_policy.allowed_capabilities` must
explicitly include `codex_request_envelope`, and the resolved route must set
`capabilities.responses.codex_request_envelope=true`. Missing or malformed key
policy fails before route/database work; a missing/false route flag fails before
Redis, pricing, quota, or provider work. Neither endpoint/model permission nor
Codex-like headers grants this capability.

Bounded `client_metadata` presence also triggers both gates. Only the pinned
0.147.0 installation/session/thread/window/turn key vocabulary is accepted and
all values must be capped strings. The gateway does not parse embedded
`x-codex-turn-metadata` JSON. After validation, it drops the complete object;
client metadata is never forwarded, persisted, logged, audited, metered,
hashed, exported, or echoed. Prompt-cache values and message IDs are forwarded
only as validated opaque provider input and are never persisted, logged,
audited, exported, echoed, or used as identity/state authority.

If `store` is omitted, SLAIF injects `store=false` before provider forwarding so
the gateway remains stateless even when an upstream default would store
responses. Explicit `store=true` requires `stream=false` and
`capabilities.responses.stored_responses=true`; it persists only safe provider
response reference metadata after a successful provider create response with an
ID. If `max_output_tokens` is omitted, ordinary Responses injects the existing
1,024 default output cap. A request with all four existing Codex gates uses its
strict route numeric default instead (32,768 for the qualification profile),
bounded by route/operator maximums and the selected context-admission policy.
The optional top-level route `codex_context_admission` is strictly
`gateway_estimate` (also the omitted default) or `upstream`. The former checks
estimated input plus effective output against `codex_limits.context_window_tokens`;
the latter sends the capped request to a qualified backend for actual tokenized
context validation and generation clipping. In upstream mode the route context
value remains required numeric/readiness metadata, not a hard estimate-based
rejection threshold. Accounting, pricing and rate admission still use the full
conservative reservation, including the output cap; operator input/output
ceilings and all authorization, payload, media and replay rules still apply.
An unknown value, null or wrong type is rejected as
`responses_codex_context_admission_invalid`. This setting neither increases
backend capacity nor guarantees automatic recovery from a real backend overflow.
See [Qwen context-admission configuration](codex-tuning-qwen.md#context-admission-for-a-clipping-backend).
The
1,050,000/128,000 qualification limits and pricing multipliers are configured
model data, not universal hardcoded facts. The route-side requirement is
fail-closed: a key holding all four Codex grants requires the resolved route
to set all four Codex route flags, including
`capabilities.responses.codex_encrypted_reasoning_replay=true`, plus a valid
top-level route `codex_limits` object (`context_window_tokens`,
`default_max_output_tokens`, and `max_output_tokens` with default ≤ max <
context), or route resolution denies with
`responses_route_capability_not_supported` or
`responses_codex_limits_invalid` before Redis, pricing, quota, or provider
work. Registered Codex profile readiness treats the profile's context and maximum
output as minimum route allowances. The route default must be at least the
profile's default output. The injected route default is governed by current
route policy, whose parser requires `default_max_output_tokens <= max_output_tokens`;
it may exceed the frozen profile's maximum requested output. A padded gateway estimation
ceiling does not rewrite the conservative client catalog's context or compaction
threshold; malformed or insufficient route limits still deny readiness. This
readiness comparison changes neither runtime request admission nor forwarding.
Codex pricing is complete only when the resolved pricing row also
provides `cached_input_price_per_1m`, `reasoning_price_per_1m`, and
`pricing_metadata.codex_accounting` holding a positive integer
`long_context_threshold_tokens`, positive decimal-string
`long_context_input_multiplier` and `long_context_output_multiplier`, and
exactly one of `cache_write_input_price_per_1m` (non-negative decimal
string) or `cache_write_input_multiplier` (positive decimal string); partial
or unknown metadata fails closed with `invalid_pricing_data` before backend
work. Streaming uses typed Responses SSE events such as
`response.created`, `response.output_text.delta`, `response.completed`, and
`error`; SLAIF does not translate Responses streams into Chat Completions
chunks.

`POST /v1/responses/input_tokens` accepts the supported stateless local input
subset for counting only: `model`, `input`, `instructions`, `text`, local
function/custom `tools`, `tool_choice`, `parallel_tool_calls`, and `truncation`
(`auto` or `disabled`). It rejects create-only and stateful fields including
`stream`, `store`, `max_output_tokens`, `background`, `previous_response_id`,
`conversation`, and `reasoning`. The endpoint requires explicit key permission
for `/v1/responses/input_tokens`, a model route for `/v1/responses/input_tokens`,
and `capabilities.responses.input_token_count=true` in addition to
`responses.text=true` and `responses.stateless=true`. Image, file, function
tool, and custom tool inputs still require their existing explicit route
capabilities. The provider response is forwarded only when it has the official
shape `{"object":"response.input_tokens","input_tokens":...}`.

The input-token count endpoint does not create a Response, does not inject
`store=false`, does not inject or require `max_output_tokens`, does not reserve
generation quota, and does not create a normal generation usage ledger row. It
is a provider-reported metadata call for admission/planning compatibility.

`POST /v1/responses/compact` accepts a deliberately narrower text-focused
subset: `model`, required `input`, and optional `instructions`. The compact
input may be a non-empty string or a message item array with string content or
`input_text`/`output_text` content parts. Message `id`, `type=message`, and
bounded status metadata are preserved as inert provider payload fields when
supplied. Compact rejects `stream`, `store`, `background`, `conversation`,
`previous_response_id`, tools, hosted-tool fields, media/file/audio inputs,
file IDs, and unknown fields. It routes through `/v1/responses/compact`,
requires `capabilities.responses.compact=true`, uses endpoint-specific pricing,
reserves quota with `RESPONSES_COMPACT_DEFAULT_MAX_OUTPUT_TOKENS`, and
finalizes from provider usage. Provider compact responses without usage fail
safely and are not finalized as zero-cost success.

An independently gated Codex V1 compact request requires all four existing
Codex key/route capabilities plus default-off `codex_compaction`, strict
`codex_limits`, and the ordinary endpoint/model/provider/pricing policy. It may
carry only the exact pinned model, history, instructions, tools,
`parallel_tool_calls`, reasoning, `prompt_cache_key`, and text controls. It
rejects `stream`, `store`, `include`, `tool_choice`, background, hosted/MCP
authority, V2 `compaction_trigger`, provider-state IDs, media, and unknown
fields. Prior reasoning/tool/compaction history must pass same-key HMAC lookup
before side effects. For opaque reasoning/compaction, a different compact
route row requires explicit same-provider/same-upstream-model compatible-route
metadata. Verified plain tool history does not need that route exception.

With all five Codex key capabilities, pinned create/compact history may also
contain exact `internal_chat_message_metadata_passthrough` on message (including
omitted `type`), reasoning, function/custom call and output, or compaction
items. The value must be null or a canonical JSON object no larger than 32,768
bytes. The gateway copies the item, validates only that type/size boundary, and
drops the field before ordinary item validation, canonicalization, metering,
replay/HMAC extraction, or forwarding. It contributes zero input tokens and
cannot reach provider bodies, persistence, logs, audits, metrics, exports,
errors, or safe evidence. `additional_tools`, hosted or unknown item types,
ordinary requests, missing-gate requests, and other endpoints continue to
reject the field rather than dropping or forwarding it.

Fully gated Codex client-tool history may preserve optional bounded `id` on
`function_call_output` and `custom_tool_call_output`. A present value must pass
the existing 128-character ASCII-safe Codex item-ID validator, is canonicalized
unchanged, contributes its complete canonical bytes to input-token/cost
estimation, and must be unique across every request history item ID. It is not
a separate replay/HMAC reference: the output remains authorized only by the
preceding matching HMAC-owned call and `call_id`. Absent IDs retain
the prior canonical shape. Ordinary outputs, malformed or duplicate IDs,
unknown fields, orphan/result-before-call/cross-type pairs, and linkage mismatches remain
denied. Raw output IDs are transient provider input and never enter safe
evidence or persistence.

The pinned V1 compact request does not carry `max_output_tokens`. SLAIF keeps
that field absent in the provider request while using the configured compact
endpoint default (12,000 by default), capped at applicable maxima, as output
exposure for context admission, quota reservation, pricing, and safe evidence.
It does not substitute the create-route default or maximum. Ordinary Responses
continues to use its configured create default when the client omits a limit.

The Codex provider response must contain supported final usage and exactly one
opaque `compaction` item with a safe ID and non-empty capped encrypted content.
Its top level allows only required `output` and `usage` plus optional validated
`id`, `object`, and `created_at`; unknown fields, malformed metadata or usage,
extra output, and plaintext item fields are rejected.
After finalized PostgreSQL accounting, SLAIF stores only a versioned composite
HMAC over both opaque values plus safe ownership/routing/expiry metadata before
recording the normal compact success metric and returning success. HMAC
persistence failure remains charged but returns a safe 500-class error and no
normal success metric. Neither raw value is stored or inspected. Later gated create
or compact history must prove that composite HMAC. This is client-managed
opaque V1 history, not local content storage; V2, background, and hosted tools
remain unsupported.

Structured text output is a text-output constraint, not a tool or hosted
provider-side authority. JSON object mode uses
`text.format={"type":"json_object"}` and requires explicit
`capabilities.responses.json_mode=true`. JSON schema structured output uses
`text.format={"type":"json_schema","name":...,"schema":...}` with optional
`description` and `strict`, and requires explicit
`capabilities.responses.structured_outputs=true`. JSON schemas are forwarded
only inside this explicit `text.format` container, are capped, counted in the
admission-time input estimate, and are not stored or logged. Structured
`stream=true` requests are intentionally rejected in this slice; plain text
Responses streaming remains supported when the route advertises streaming.

Responses input item arrays are accepted only for stateless message input.
Supported item shapes are simple message objects such as
`{"role":"user","content":"..."}` and explicit message items such as
`{"type":"message","role":"user","content":[{"type":"input_text","text":"..."}]}`.
Supported roles are `user`, `assistant`, `system`, and `developer`; content may
be a non-empty text string or a bounded list of `input_text` content parts.
On the exact `codex-0.149-responses-v1 -> local-coding-v1` pair, an `assistant`
message may additionally contain the bounded history part
`{"type":"output_text","text":"..."}`. The part shape is exact, text must
be non-empty valid Unicode, existing per-item and request-wide text caps apply,
and its UTF-8 bytes are included in ordinary input metering and token
estimation. Other client policies and message roles continue to reject
`output_text` before forwarding.
User-message content arrays may also include bounded `input_image` parts shaped
as `{"type":"input_image","image_url":"...","detail"?:...}` when the resolved
route sets `capabilities.responses.image_input=true`. Supported image sources
are fully-qualified `http`/`https` URLs without embedded credentials or
fragments, and `data:image/png|jpeg|webp|gif;base64,...` data URLs. Supported
detail values are `auto`, `low`, `high`, and SDK-supported `original`; omitted
detail is omitted upstream so the provider default applies. SLAIF does not
fetch remote URLs, decode image pixels, rewrite image data URLs, store/log image
URLs or base64 payloads, or infer final billing from bytes. Image URL/data URL
material is included in conservative admission estimates unless an explicit
route media policy replaces encoded image bytes with a fixed or dimension-based
budget. The opt-in geometry policy reads bounded inline PNG/JPEG/static-WebP
headers without decoding pixels, fetching URLs, or rewriting content; unknown
sources keep the fixed fallback. See [media input estimation](media-input-estimation.md).
Final accounting uses provider usage/cost once.
User-message content arrays may include bounded `input_file` parts shaped as
`{"type":"input_file","file_url":"https://..."}` when the resolved route sets
`capabilities.responses.file_input=true`. File URL input must be a fully
qualified HTTPS URL without embedded credentials or fragments and with an
allowed extension. User-message content arrays may also include inline file
data shaped as
`{"type":"input_file","filename":"document.pdf","file_data":"data:application/pdf;base64,..."}`.
Inline file data requires a safe basename filename with an allowed extension
and a configured base64 data URL MIME type. SLAIF does not fetch file URLs,
parse, OCR, index, extract text from, or store/log file URLs, filenames, data
URLs, or base64 payloads. File URL/data URL material is included in
conservative admission estimates, while final accounting uses provider
usage/cost once. `input_file.file_id` remains unsupported until `/v1/files`
ownership and provider-file lifecycle are implemented.
Function-call and custom-tool-call items are accepted only for the exact gated
Codex replay described below. Exact opaque encrypted reasoning is accepted only
for that separately gated replay. Other call items, arbitrary reasoning/stateful
items, hosted-tool items, and audio content parts are rejected before Redis
rate limiting, pricing lookup, quota reservation, or provider forwarding.
`input_image.file_id` remains
unsupported until `/v1/files` ownership and provider-file lifecycle are
implemented. String-only
`function_call_output` items are supported as ordinary stateless input for local
function-tool follow-up requests; image/file outputs in tool-result items remain
rejected. Input item arrays use the same Responses text/stateless route
capability as string input; image input additionally requires
`capabilities.responses.image_input=true`, and file input additionally requires
`capabilities.responses.file_input=true`. They compose with plain text streaming
and non-streaming structured `text.format`. Structured streaming and ordinary
top-level function-tool streaming remain rejected outside the exact Codex 0.149
Local pair, whose separately gated reasoning/function/message event profile is
described below.

Responses local function tools are supported only as caller-side intent. SLAIF
forwards bounded function definitions shaped as
`{"type":"function","name":...,"parameters":...}` with optional `description`
and `strict` when the resolved route sets
`capabilities.responses.function_tools=true`. Function names, descriptions,
per-tool schemas, total tool schema bytes, and tool counts are capped. A named
`tool_choice` must reference a declared function in the same request. SLAIF
does not execute functions, does not add a special tool billing category, and
does not police downstream application behavior after a model returns a local
function-call item. Function definitions and string tool outputs are ordinary
input material for admission estimates; final accounting still uses provider
usage/cost once.

Responses local custom tools are supported only as caller-side intent for
stateless non-streaming requests. SLAIF forwards bounded custom tool
definitions shaped as `{"type":"custom","name":...}` with optional
`description` and optional `format` when the resolved route sets
`capabilities.responses.custom_tools=true`. Omitted `format` preserves the
OpenAI default of unconstrained text. Supported explicit formats are
`{"type":"text"}` and
`{"type":"grammar","syntax":"lark"|"regex","definition":...}`. Custom tool
names, descriptions, grammar definitions, total custom format bytes, and tool
counts are capped. A named custom `tool_choice` must reference a declared
custom tool in the same request. SLAIF does not execute custom tools, inspect
or store generated custom tool input, add a special billing category, or police
downstream application behavior after a model returns a local custom-tool call
item. String-only `custom_tool_call_output` items are supported as ordinary
stateless input for caller-managed follow-up requests; content arrays,
image/file outputs, and `custom_tool_call` input items remain rejected.
`stream=true` with custom tools or custom-tool outputs is rejected in this
slice.

The first slice supports OpenAI Responses forwarding to `/v1/responses` when
the selected route explicitly advertises Responses text/stateless capability
and a `/v1/responses` pricing row exists. Streaming additionally requires
`capabilities.responses.streaming=true` and a streaming-capable route.
OpenRouter Responses forwarding, including streaming, is implemented only for
explicitly configured `/v1/responses` OpenRouter routes; OpenRouter support
remains beta/stateless and is not enabled by model allowlist alone.

The bounded Codex envelope composes with this existing route policy but does
not broaden it. A separately gated `additional_tools` input slice accepts only
the pinned `functions` namespace (`exec`, `wait`, `request_user_input`) and
`collaboration` namespace (`followup_task`, `interrupt_agent`, `list_agents`,
`send_message`, `spawn_agent`, `wait_agent`). It requires both
`codex_request_envelope` and `codex_client_tools` on the key and route; neither
implies the other or ordinary top-level function/custom-tool permission.
Namespace/tool placement and types are exact, schemas/grammar/descriptions are
bounded, `exec` must use an allowlisted grammar, and `tool_choice` is limited to
`none`, `auto`, or `required`. Hosted/MCP/provider authority, arbitrary or
nested namespaces, gateway execution, and background/storage expansion still
fail closed. Child function/custom descriptions use a fixed 20,000-byte per-
description qualification cap only in this exact gated taxonomy, with 32,768
bytes total across namespace and child descriptions. Namespace and ordinary
top-level function/custom descriptions keep their 4,096-byte limits. Approved
`functions.request_user_input` may use singular schema property `header` only
at `parameters.properties.questions.items.properties.header`, where it is a
short UI label. Recursive scanning remains active below and beside that exact
property; plural/alternate header fields, other paths/tools, and every provider
authority marker still fail closed. Ordinary tool behavior is unchanged.
All approved envelope, message-ID, declaration, description, schema, grammar,
and choice
bytes increase the conservative admission estimate; safe estimation evidence
contains only approved categories and aggregate bytes/tokens, never private
values. Dropped client metadata is size-capped but is not provider-billed input.

The 0.149 module version `5` additionally accepts an optional bounded `id`
on the `additional_tools` declaration item itself. A present non-null ID
must pass the existing bounded ASCII Codex item-ID pattern before
canonicalization; omitted or null IDs retain the prior canonical shape, and
unknown fields remain rejected with every existing gate unchanged.

The Codex 0.162 module accepts the same gated `additional_tools` slice under
a wider finite taxonomy: strict built-in namespaces `functions` and
`multi_agent_v1`, dynamic namespaces matching
`^mcp__codex_apps__[a-z][a-z0-9_.-]{0,63}$`, at most 16 namespaces, 256
tools total, 256 tools per namespace, 20,000 bytes per tool description,
262,144 bytes of total namespace/tool description bytes, 4,096 schema
properties per tool, and the existing schema, depth, byte, and recursive
authority checks. Tool names are pattern-validated and unique per
namespace; the default profile DATA (revision 8) keeps
`^[a-z][a-z0-9_.-]{0,63}$` for the strict built-in namespaces while dynamic
`mcp__codex_apps__*` connector namespaces additionally accept the bounded
leading-underscore form
`^(?:[a-z][a-z0-9_.-]{0,63}|_[a-z][a-z0-9_.-]{0,62})$` (64 characters
total) — a DATA-defined rule with a file-updatable leading-underscore
ceiling — with exact names preserved to the provider and in replay and the
shared downstream function-name intersection unchanged (hyphen permitted,
dot not). The full operator-supplied 197-name/type diagnostic capture
qualifies the shipped regression fixture
(`tests/fixtures/codex/0.162.1/connector-tool-names-197-v1.json`,
SYNTHETIC-wrapped supplemental evidence, not a runtime inventory or
selected policy identity); all 197 names pass the registered module plus
the shared request policy with exact order, names, and types preserved.
The
official isolated 0.162.1 capture observed 7 `functions` tools and 5
`multi_agent_v1` tools as a sample of a larger built-in vocabulary (the
operator profile reports 11 functions), so no exact built-in tool list or
count is pinned or required. On the exact
`codex-0.162-responses-v1 -> local-coding-v1` pair only, one bounded
normalization lowers the validated initial `additional_tools` prefix into
the existing top-level namespace `tools` array before final serialization
and HMAC signing, then discards the declaration item and its protocol ID
while preserving the remaining input, as described in
[`provider-forwarding-contract.md`](provider-forwarding-contract.md). It
changes no tool-availability semantics, applies to no other profile or
server pair, and a declaration at any later input position fails closed.
This single-initial-declaration law applies unchanged to the packaged
default and every unmodified shipped preset/profile WITHOUT the feature
(the engine selects the explicit profile flag, not a revision
heuristic).

**Versioned declaration history (profile-selected positional-update
mode).** The shipped `codex-0.167.1` preset (DATA revision `16`)
activates the bounded positional-update lifecycle for the same gated
`additional_tools` slice; every unmodified shipped preset/profile
WITHOUT the feature keeps the law above. In this mode, `additional_tools` items are incremental
adds/changes at any validated input position (each still passing the
per-declaration taxonomy, schema, description, and byte law), and
removals arrive only as standalone developer
notices that begin with one of the EXACT pinned bundled headers and fully
parse under the pinned upstream grammar (at most two sections, `- `
lines, bounded names/bytes). A recognized candidate that then fails the
pinned grammar is a fixed safe refusal; every other developer message —
including customized or reworded removal wording, which cannot be
reliably recognized after upstream metadata stripping — is ordinary
history with no removal or authorization effect. An ordinary developer
instruction is never an addition or authorization source. Tool calls
bind immutably to the identity active at their own position: a later
declaration never authorizes an earlier call, a removed tool cannot be
newly called, a same-name `function`/`custom` redefinition rebinds only
later calls, and a `namespace`-omitted call resolves by ONE unambiguous
active `(name, kind)` match (zero or ambiguous matches refuse). The
gateway compiles the validated declaration metadata out of the FORWARDED
body only — every declaration item and inert ID, every validated removal
notice, and the exact pinned incremental hint only when it is a
standalone developer text (a string or exactly one `input_text` part)
immediately preceding a validated declaration
— while
preserving every other input item (roles, contents, IDs, relative
order); a historical call that omits `namespace` is forwarded with its
bound namespace materialized from the immutable per-call facts, so
distinct histories that converge on the same final catalog still
produce distinct provider bodies. The FINAL active catalog is
forwarded as top-level `tools`; the canonical incoming history remains
the validation/HMAC/resource representation. A new-mode request with no declarations
materializes an empty active catalog, so any generated tool call is
denied in non-streaming output and SSE. Replay ownership: every
validated actual call must yield exactly one candidate (a fixed safe
denial otherwise, never a silent omission), bound to its original
`call_id`/identity; the ID-less call form is qualified only for this
mode (or the existing 0.149 path) AND only when the selected profile
spec declares `allow_idless_tool_call_replay`, retaining the deferred
same-key CALL-ID HMAC check after local route/pair validation.
Transports translate historical calls per validated binding (native
wire names or portable names); a profile that would reorder
developer/system text for a lifecycle request is refused exactly
(`upstream_llm_bindings_placement_conflict`) unless the instructions
already form the leading prefix, to preserve ordinary instruction
chronology in the forwarded body (validated removal notices are already
compiled out) — identically in the pre-admission preview and the
transport. This MODULE is create-only: compact is unqualified for it
(the 0.162 module pairs only with local server modules and the local
coding auxiliary endpoint is denied), and frozen 0.147/OpenAI compact
behavior is unchanged.

Streaming call events and replay require a third capability,
`codex_streaming_tool_events`, on both the key and route in addition to the two
capabilities above. The key denial occurs before route/database work and route
denial before Redis, pricing, quota, or provider work. A request-scoped
validator accepts only the documented created/in-progress, output-item
added/done, function-argument delta, custom-input delta, reasoning
summary-part/text, reasoning-text, output-text, and completed event families.
It enforces bounded IDs, indexes, deltas, cumulative values, sequence, exact
request declarations, and call/item linkage frame by frame. Unknown events,
orphan/duplicate/mismatched calls, hosted authority, and provider failure/error
terminals become a safe gateway error rather than unchecked passthrough.

For the exact `codex-0.149-responses-v1 -> local-coding-v1` pair, the profile
is stricter than this generic validator. It accepts only the reviewed response,
reasoning, one declared local function-call, and assistant-message lifecycles.
Each event has its exact bounded field set and coordinates; terminal
`response.output` and detailed usage are validated independently, and
completion is refused while an item or part remains active. Unknown, reordered,
duplicate, smuggled hosted/MCP, malformed, or oversized events fail closed.
Streamed content, arguments, identifiers, and raw events are transient and are
not persisted or logged.

A next stateless request may replay only the exact validated declared function
or approved custom call with exactly one later matching output. Multiple calls
may precede their results, and results may finish in either order; calls/results
are paired by call ID and kind, never by adjacency. This also applies when the
current request disables parallel generation: prior parallel history remains
valid. Validated reasoning and assistant commentary remain in their original
positions. Legacy profiles require pending calls to resolve before new user
input. The explicit positional-update mode additionally preserves interleaved
user messages with later matching results, as described under
[interrupted positional tool history](#interrupted-positional-tool-history).
Ordinary system/developer instructions and compaction still require resolved
calls; validated positional declaration metadata keeps its existing exception.
All history remains subject to
the existing input-item/byte ceilings and per-call HMAC ownership checks.
Function output is a bounded string. For the pinned Code Mode `functions.exec`
path, custom output may also be its bounded exact list of `input_text` parts.
Orphans, results before calls, duplicates, unknown names/namespaces/types, mismatched
call IDs, unapproved authority, and oversize arguments/results are rejected.
Reconstructed items are deep-copied and all canonical bytes are counted as
input.

Provider-encrypted reasoning output and replay additionally require the
independent default-off `codex_encrypted_reasoning_replay` capability on the
key and route together with `codex_request_envelope`. The exact reasoning
`response.output_item.done` shape requires a bounded ID, exact summary-text
array, and non-empty opaque `encrypted_content` under per-item and cumulative
caps. The replay request additionally permits only the pinned client's exact
`content=null`; the done event itself remains the exact four-field item.
Plaintext/non-empty `content`, wrong-event placement, unknown/status/authority
fields, and malformed or oversized values fail closed. The accepted upstream
frame remains unchanged in transit.

Fully validated reasoning and function/custom done items receive reusable
HMAC-only references with a configurable TTL (default and maximum: 365 days) after final provider usage and successful
PostgreSQL accounting. A replay request must resolve every item/call ID to the
same key and approved kind/tool identity before Redis/pricing/quota/provider
work. Verified client function/custom-tool history is portable across routes,
providers and models; opaque reasoning/compaction must additionally match
provider/route/model. Destination policy and capabilities still apply. See
[model switching](codex-model-switching.md). Raw IDs,
digests, encrypted reasoning, summaries, arguments, and results never persist
or appear in logs/metrics/audit/errors. Cross-key, expired, unavailable HMAC
version, and compatibility mismatches deny safely. Client-managed replay cannot
combine with `previous_response_id`, stored Response state, or `conversation`.
Codex/the downstream client owns local tool execution; SLAIF does not execute
the call. The bounded V1 compact slice above does not establish full
CLI-through-production-provider compatibility.

## Stored Response Lifecycle

The first stateful lifecycle slice is intentionally limited:

- `store=true` is accepted only for non-streaming `POST /v1/responses`;
- the resolved route must advertise
  `capabilities.responses.stored_responses=true`;
- `stream=true` with `store=true` is rejected;
- successful stored create persists only a safe local response reference after
  the provider returns an `id`;
- `GET /v1/responses/{response_id}` and
  `DELETE /v1/responses/{response_id}` are proxied only after the authenticated
  gateway key owns an active local reference for that provider response ID;
- missing, non-owned, or locally deleted references return an OpenAI-shaped
  404 and are not proxied upstream.
- `GET /v1/responses/{response_id}/input_items` is proxied only after the same
  local ownership check and only when the stored route advertises
  `capabilities.responses.list_input_items=true`;
- input-item listing supports only validated `after`, `limit`, `order`, and a
  conservative `include` allowlist, and forwards only validated query
  parameters to the owning provider;
- SLAIF returns the provider list response without storing or inspecting
  input-item content;
- `previous_response_id` is accepted only for non-streaming create requests
  after the referenced provider response ID resolves to an active local
  reference owned by the authenticated gateway key;
- `previous_response_id` requires
  `capabilities.responses.previous_response_id=true`;
- if `store=true` is combined with `previous_response_id`, the route must also
  advertise `capabilities.responses.stored_responses=true`, and the new
  provider response reference is persisted after a successful provider response;
- unknown, non-owned, deleted, provider-mismatched, or route-incompatible
  previous response IDs return an OpenAI-shaped 404 and are not proxied
  upstream.
- `POST /v1/conversations` creates an empty provider conversation only;
  initial items/metadata are rejected in this first slice so SLAIF does not
  validate or store conversation item content;
- successful conversation create persists only a safe local conversation
  reference after the provider returns an `id`;
- `GET /v1/conversations/{conversation_id}` and
  `DELETE /v1/conversations/{conversation_id}` are proxied only after the
  authenticated gateway key owns an active local reference for that provider
  conversation ID;
- `POST /v1/responses` with `conversation` is accepted only for non-streaming
  requests after the provider conversation ID resolves to an active local
  reference owned by the authenticated gateway key;
- `conversation` requires `capabilities.responses.conversations=true` on the
  resolved Responses model route and cannot be combined with
  `previous_response_id`;
- unknown, non-owned, deleted, provider-mismatched, or route-incompatible
  conversation IDs return an OpenAI-shaped 404 and are not proxied upstream.
- `POST /v1/conversations/{conversation_id}/items` accepts only bounded text
  message items and rejects hosted-tool, tool-output, media, file, audio, and
  provider-side authority markers;
- `GET /v1/conversations/{conversation_id}/items` supports only validated
  `after`, `before`, `limit`, `order`, and conservative `include` query
  parameters;
- `GET /v1/conversations/{conversation_id}/items/{item_id}` supports only the
  same conservative `include` query parameter, and delete supports no query
  or body payload;
- all conversation item endpoints first require an active local conversation
  reference owned by the authenticated gateway key, use the provider
  conversation ID from that reference, and return OpenAI-shaped 404 without
  provider proxying for unknown, non-owned, deleted, or incompatible
  conversations.

The local response reference stores provider response ID, gateway key/owner
metadata, provider, requested/upstream model, endpoint, route/status/timestamps,
and safe provider request metadata only. SLAIF does not store prompts,
completions, raw request bodies, raw response bodies, tool schemas, tool
inputs/outputs, image/file URLs, media payloads, provider keys, plaintext
gateway keys, token hashes, or one-time secret material.

The local conversation reference stores provider conversation ID, gateway
key/owner metadata, provider, endpoint, route/status/timestamps, and safe
provider request metadata only. SLAIF does not store conversation items,
prompts, completions, raw request bodies, raw response bodies, tool schemas,
tool inputs/outputs, image/file URLs, media payloads, provider keys, plaintext
gateway keys, token hashes, or one-time secret material.

Retrieve/delete/input-item listing are control-plane proxy calls: they do not
reserve output quota or create normal generation usage ledger rows. Stored
create and `POST /v1/responses` with `conversation` remain ordinary generation
requests and use the existing reservation/finalization accounting path.
Conversation create/update/retrieve/delete and conversation item create/list/retrieve/delete
are control-plane proxy calls and do not reserve output quota or create normal
generation usage ledger rows. If a
provider returns no response ID for `store=true`, SLAIF fails safely instead of
claiming retrievable state. If provider conversation create returns no
conversation ID, SLAIF fails safely instead of claiming owned state.

Still unsupported:

- `background=true`
- MCP/connectors
- streaming `previous_response_id`
- streaming `conversation`
- `previous_response_id` on compact
- response cancel or response listing

OpenAI documents Responses as supporting background mode, response storage,
conversation state, previous response IDs, and hosted tools. OpenRouter documents
its Responses beta as stateless. SLAIF enables only the owned retrieve/delete,
owned input-item listing, owned previous-response, owned conversation, and
owned conversation item proxy slices
above and continues to fail closed on other stateful and background features
until explicit ownership mapping, quota/accounting semantics, and tests exist.

## Tool Support Policy

Responses tools must not be blindly passed through.

Rules:

- Endpoint and model permission do not imply capability permission.
- Local function tools require explicit route/model
  `capabilities.responses.function_tools=true` metadata. Endpoint/model
  permission alone does not enable them.
- Local custom tools require explicit route/model
  `capabilities.responses.custom_tools=true` metadata. Function-tool
  capability and Chat Completions custom-tool capability do not enable
  Responses custom tools.
- Image input requires explicit route/model
  `capabilities.responses.image_input=true` metadata. Chat Completions image
  capability does not enable Responses image input.
- Image count is decided by the upstream model by default, including images
  replayed in a Codex conversation. `RESPONSES_MAX_IMAGE_PARTS_PER_REQUEST=0`
  disables the gateway count cap; an operator may opt into a positive cap.
  Image byte bounds, modality gates, and token/context accounting still apply.
- File input requires explicit route/model
  `capabilities.responses.file_input=true` metadata. Chat Completions file
  capability and Responses image-input capability do not enable Responses file
  input.
- Function tools are supported only as caller-side intent because execution
  remains in the caller's application instead of inside the provider.
- Custom tools are also caller-side intent; SLAIF forwards definitions and
  preserves provider-returned custom-tool call items but never executes a tool.
- OpenAI's canonical Responses `web_search` shape is the sole implemented
  provider-hosted runtime. It permits only `search_context_size` (`low`,
  `medium`, or `high`) and a positive top-level `max_tool_calls`, requires
  `store=false`, no background/previous-response/conversation/approval
  continuation, neutral absent/`auto` tool choice, and the exact fenced
  `provider_web_search` key/route decision. Preview aliases, filters, location,
  external-web controls, returned-token controls, arbitrary instructions,
  other hosted tools, MCP, and connectors remain rejected. Published per-call
  fee and provider token usage use the PostgreSQL full-balance fence and
  unknown-evidence hold. Both non-streaming and bounded typed-SSE execution are
  implemented with mocked providers; no real-provider qualification is claimed.
- File search and code interpreter/container tools require explicit policy,
  pricing, data ownership, and audit treatment before implementation.
- MCP/connectors are excluded from RC2.
- Image generation, computer use, shell, hosted patch/application tools, and
  external MCP/connectors are excluded unless explicitly approved in a later
  contract.

OpenAI documents hosted tools including web search, file search, function
calling, remote MCP, code interpreter/container, computer use, image generation,
shell, tool search, and patch-style tools. RC2 must treat those as separate
security and cost surfaces, not as generic JSON passthrough.

The qualified web-search contract is content-free: no prompt, query, URL,
source, result, citation, tool content, OAuth token, or provider secret is
persisted, logged, returned in safe evidence, or reconstructed into a provider
body beyond the approved declaration and `max_tool_calls`.

Current Chat Completions policy already applies the same fail-closed boundary
for implemented `/v1/chat/completions`: local function tools are allowed as
client-side behavior, non-streaming local custom tools are allowed only behind
explicit route capability and ordinary token accounting, while hosted/provider-side tools, MCP/connectors,
`web_search_options`, search-specific models, `background=true`, and
`external_web_access` are denied before provider forwarding. A Chat Completions
field registry also rejects unknown top-level fields, non-default service
tiers, streaming custom tools, streaming audio output, and unsupported broader
multimodal media-response content until those features have explicit policy,
pricing/accounting, forwarding, and tests. Chat Completions image input, inline
file input, audio input to text output, and non-streaming audio output are
separate route-enabled Chat Completions features and do not implement image
generation, `/v1/files`, hosted file search, retrieval, `/v1/audio/*`, Realtime,
or any Responses behavior. Chat Completions multiple choices are a separate bounded
request-shape feature that requires explicit `chat_multiple_choices` route
metadata and does not implement or imply any Responses behavior. This hardening
is separate from the stateless Responses text foundation.
The Chat Completions multimodal/audio/file evidence and roadmap are documented
separately in
[`chat-completions-multimodal-investigation.md`](chat-completions-multimodal-investigation.md);
that document does not change the planned Responses API boundary.

## Accounting Model

The existing reserve-before-provider-call model remains mandatory:

1. Authenticate gateway key.
2. Check endpoint/model/provider/tool policy.
3. Estimate input, output, tool-call, and fixed request cost.
4. Reserve PostgreSQL hard quota before provider forwarding.
5. Forward to the selected provider after reservation.
6. Finalize actual usage and cost from provider usage metadata.

For streaming Responses, SLAIF reserves before opening the provider stream,
forwards typed SSE events without storing streamed deltas, and finalizes once
from provider usage on the completed response event. The `response.completed`
event is held until usage-backed finalization succeeds. If an upstream provider
also emits `data: [DONE]`, SLAIF does not forward it as a normal success marker
before finalization; it is emitted only after the completed event on successful
finalization. Missing completed-event usage is not treated as zero cost; the
request is finalized as estimated interrupted usage when token-bearing output
was already observed, and the client receives a safe typed `error` event
instead of a normal terminal success marker.

The production `local-coding-v1` path adds a module-local raw-byte boundary
before typed validation. It permits only identity content encoding and uses
static ceilings of 25,296,903 bytes per line, 25,573,379 bytes per frame,
25,296,896 joined `data:` bytes, and 2,048 data segments. These values are
derived from the exact Codex/Local semantic budget and worst-case JSON escaping
allowance in the [provider-forwarding contract](provider-forwarding-contract.md)
and cannot be raised by route or provider metadata. The response envelope is
the exact pinned vLLM 0.27.1 `ResponsesResponse` field set; `input_messages`,
`output_messages`, `kv_transfer_params`, and `ec_transfer_params` must remain
absent/null on the Gateway path. Invalid UTF-8,
invalid/non-object JSON, unknown response-envelope fields, malformed EOF, and
overflow become safe provider parse errors; the upstream response is closed on
failure, cancellation, or consumer close.

Within that field set, strict `response.created` and `response.in_progress`
events admit only the source-emitted progress state: present `output` is the
empty list and present `usage` is null (either field may remain absent in
minimal compatibility fixtures). The completed event is different: its
`output` and `usage` values remain required and are checked by the existing
strict lifecycle, cardinality, semantic-size, and detailed-usage validators.

For a successful gated Codex replay stream, finalized accounting is followed by
a same-key/source-ledger verification and HMAC-only reference commit while
`response.completed` remains held. Reference persistence failure emits a safe
typed error and suppresses normal completion while preserving the already
charged/finalized usage. Missing usage, malformed/provider-error events, and
disconnects never create usable references.

Streaming live-burn margin for Responses typed SSE is implemented for the
currently supported stateless text-output subset and the explicitly gated
Codex streaming client-tool event slice. The governance
milestone is [`streaming-live-burn-margin.md`](streaming-live-burn-margin.md).
SLAIF counts visible output-text, function-argument, custom-input,
reasoning-summary, and reasoning-text deltas and discards their content after
counting. Matching done events do not double count prior deltas; a bounded done
value is counted only when no matching delta was observed. SLAIF may stop the
upstream stream when estimated request cost or token burn crosses the cutoff,
and withholds the threshold-crossing event. Provider final usage remains
authoritative when it arrives before an abort. Missing usage, provider error,
or client disconnect after any counted output finalizes as estimated
interrupted usage rather than normal success. This feature does not enable
background mode, cancel, response listing, Responses audio, or stateful
streaming with `store=true`, `previous_response_id`, or `conversation`.

Current Chat Completions already uses admission-time budget checks plus
post-call spend accounting. Successful Chat Completions calls finalize actual
usage even when actual tokens or cost exceed the reservation, record safe
reservation-overrun and cost-source metadata, and rely on negative-balance
lockout for subsequent calls. This hardening does not implement
`/v1/responses` or `/v1/completions`, and it does not add multimodal/audio/file
pricing.

Responses input item text and item wrappers are included in the normal
admission-time input estimate. They do not create a new billing category; final
accounting still uses provider-reported usage/cost once.

The versioned external-tool contract defines two quota modes and stores their
canonical key/template/route policy plus audited operator configuration.
`strict_bounded` is current/default and denies
provider-hosted/external authority. Existing client-operated `function`,
`custom`, gated `namespace`, `local_shell`, and client-side `apply_patch`
workflows remain under their independent policies. `external_tool_fenced` is an
implemented standard-key opt-in only for the exact OpenAI Responses
`provider_web_search` key/route intersection. It requires operator ceilings,
finite positive request/token/EUR limits, final-usage/final-cost evidence, and
literal overrun acknowledgement.

The fenced promise is exact: one admitted provider-hosted external-tool request
may exceed the key's remaining token or cost quota before SLAIF regains control.
SLAIF will reject concurrent requests for that key while the request is
unresolved, finalize authoritative provider usage/cost when available, reject
following requests after exhaustion, and retain a blocking accounting hold
when final cost is missing, ambiguous, interrupted, or awaiting reconciliation.

Provider file search, code interpreter, hosted shell, image generation,
computer use, tool search, skills, remote MCP, connectors, and provider URL
fetch have separate canonical capability IDs. Unknown/malformed/mixed authority
fails closed. Client MCP/network behavior outside provider wire authority is a
client responsibility; SLAIF cannot claim to observe or block undeclared client
action. Provider background execution, stored/previous-response state, and
provider authentication remain distinct unsupported surfaces and are not
implicitly enabled. The bounded OpenAI web-search runtime uses the locked key
row as its concurrency authority, reserves the full remaining balance, and uses
the manual accounting hold/reconciliation path for unknown outcomes. Its exact
overrun and one-winner concurrency promise is implemented and PostgreSQL-backed.
Every other provider-hosted/external family remains deny-only.

## Key Policy

Responses is default-off per key.

Required policy controls:

- explicit Responses-enabled checkbox
- endpoint allowlist entry for `/v1/responses`
- existing allowed model and provider checks
- allowed tool types
- model/tool-specific caps
- maximum input tokens
- maximum output tokens via `max_output_tokens`
- maximum built-in tool calls via `max_tool_calls`
- maximum single-request estimated cost in EUR
- explicit unsupported-field rejection for stateful/background features
- explicit per-key `codex_request_envelope` capability for the bounded non-tool
  envelope; no default or trusted-calibration discovery grant
- explicit per-key `codex_client_tools` and
  `codex_streaming_tool_events` capabilities for the pinned declaration and
  streaming round-trip slices; no default or trusted-calibration discovery
  grant

Leaving Responses disabled must continue to reject `/v1/responses` before route
resolution, pricing, quota reservation, or provider forwarding.

## Key Templates

Usable Responses policies require key templates. Durable template records and
immutable revisions now exist for reviewed calibration-derived Chat Completions
policy snapshots and for a safe local/stored Responses policy summary. The
Responses template policy surface is provenance metadata for implemented local
capabilities only; it is not a raw request/tool-schema store and it does not
bypass route/model capability enforcement.

Template requirements:

- templates are versioned/snapshotted;
- a key created from a template records template and revision metadata;
- editing a template never silently mutates existing keys;
- applying a template update to existing keys is a separate audited workflow;
- organizers can create exactly one normal key from a selected immutable
  revision before issuing workshop keys;
- future bulk key creation can reference a template revision instead of
  duplicating every policy field per row.

For `/v1/responses`, a template revision may carry
`template_snapshot.responses_policy` with version 1, allowed local capabilities
(`text`, `stateless`, `streaming`, `json_mode`, `structured_outputs`,
`function_tools`, `custom_tools`, `image_input`, `file_input`,
`input_token_count`, `stored_responses`, `previous_response_id`,
`list_input_items`, `compact`, `conversations`, `conversation_items`,
`codex_request_envelope`, `codex_client_tools`,
`codex_streaming_tool_events`, `codex_encrypted_reasoning_replay`,
`codex_compaction`), allowed local
tool types (`function`, `custom`), an empty hosted-tool allowlist, and explicit
false storage, background, and multimodal-output flags. `stored_responses` and
`previous_response_id`, `list_input_items`, and `compact` are only safe
capability
summaries for non-streaming stored create, owned retrieve/delete/input-item
listing, owned previous-response chaining, owned conversation references,
owned conversation item proxying, and bounded text-focused compact;
they do not permit raw response IDs from user traffic, prompts, completions,
input items, compact input/output, encrypted compaction content, or response
content in template metadata. Template-to-key creation copies that
sanitized summary into gateway-key metadata. Hosted tools, MCP/connectors,
conversation state, background, raw image URLs/data, raw file URLs/names/data/base64,
raw tool definitions, schemas, generated tool inputs, and tool outputs remain
out of scope for template metadata and are rejected.

The five Codex capabilities may appear in that capability list only when the
reviewed template snapshot explicitly includes each one. Template normalization
and calibration discovery never add them by default. The streaming capability
is rejected unless both prerequisite capabilities are also present.
Client-tool declarations require the first two capabilities on the created key
and route; streaming call/replay requires all three. Encrypted reasoning replay
requires its fourth capability plus the request envelope. Compaction requires
all four earlier gates plus its fifth independent capability. Copying any
capability does not enable hosted tools, storage, background, MCP, gateway
execution, or a Codex compatibility claim.

See `docs/key-templates.md` for the current template contract and remaining
future bulk/template update workflows.

## Usage Tracking And Calibration Keys

Calibration keys let operators turn real organizer Chat Completions usage into
safer participant limits. A semi-trusted organizer, teacher, workshop lead, or
foreman can receive a relatively lenient calibration key, run the planned
seminar or workflow, and let an admin derive a stricter key template from the
observed usage window. Responses-specific detailed usage profiling remains
future work, while template revisions can already carry the safe stateless local
Responses policy summary described above.

The workflow is advisory until an admin confirms a template or key creation:

1. Create a lenient calibration key for a trusted organizer.
2. Run the representative workflow.
3. Select a source key and time window, such as the last week.
4. Review observed request, token, tool, and cost usage.
5. Choose a multiplier such as 1.5x, 2x, 3x, or a custom value.
6. Generate a proposed template with stricter per-key and per-request limits.
7. Let the admin edit assumptions before creating a template or bulk keys.

SLAIF now records a Chat Completions-first subset of safe operational metadata
in `usage_profiles` after successful accounting finalization. Trusted
calibration keys are also available for trusted organizers/admins: they are real
gateway keys with short validity and a small request limit, and they run through
normal authentication, routing, provider-secret isolation, PostgreSQL
accounting, usage ledger, usage profiling, and audit behavior. Their broad
discovery mode can observe routed Chat Completions capability needs, but they
are not participant keys and do not enable Responses API.

The table is the first persistence foundation for recommendations; it is
advisory and not invoice-grade billing truth. Admins can now generate a
preview-only calibration usage summary and strict participant-policy proposal
from CLI or admin web by selecting a trusted calibration key, time window, and
multiplier. After review, admins can create a durable template revision from the
proposal. That template creation does not create participant keys, mutate
existing key policy, or update routes/pricing. Admins can create one normal key
from a selected immutable revision, but bulk participant-key generation remains
future work. Current Responses template metadata is limited to the safe
stateless local policy summary; future Responses usage-derived recommendations
must extend the same safe metadata boundary rather than storing request or
response content.

Recommendation workflows need safe operational metadata such as:

- gateway endpoint path;
- provider and sanitized provider endpoint host/path;
- requested model and resolved upstream model;
- input, output, total, cached, and reasoning/thinking token counts when exposed
  by provider usage;
- tool call counts by type;
- safe function-tool names when available;
- provider-reported and gateway-calculated cost fields when available;
- request counts, per-request maxima, and bounded-overrun assumptions.

SLAIF must not store prompts, completions, messages, raw request bodies, raw
response bodies, raw tool payloads, raw chain-of-thought, provider keys,
plaintext gateway keys, encrypted payloads, nonces, password hashes, session
tokens, email bodies, query strings, URL fragments, credentials, signed URLs, or
bearer tokens for this workflow. Exact URL storage must be sanitized to gateway
endpoints and provider host/path only.

OpenAI exposes an input-token counting endpoint for Responses-compatible
payloads, including request shapes with tools and schemas. Provider final usage
can also expose input, output, cached, and reasoning token counts. SLAIF should
use those capabilities where available, but it must not assume every provider
exposes every tool metric, cost field, cached-token count, or reasoning-token
count. Missing provider details should be shown as assumptions in the
recommendation preview.

Derived templates can include:

- request count limits;
- input, output, reasoning, and total token limits;
- tool-call limits by type and safe function name;
- per-request maxima;
- allowed endpoints, models, and providers;
- Responses tool policy;
- maximum single-request cost and bounded-overrun estimates.

## Pricing Catalog

Local pricing remains the quota/accounting source of truth.

Planned pricing behavior:

- OpenRouter price refresh may use OpenRouter model metadata where available.
- OpenAI pricing should remain curated/manual or imported through an operator
  confirmed preview workflow unless a stable official pricing API exists.
- Pricing refreshes are previewed, confirmed, and audited.
- Pricing refreshes never silently replace production pricing rows.
- Tool pricing fields must cover per-token, per-request, per-tool-call, and
  provider-specific usage where applicable.
- Admin UI must show assumptions used for worst-case cost calculations.

See `docs/pricing-catalog.md` for the planned pricing and bounded-overrun
contract.

## Bounded hosted web-search boundary

The gateway supports one bounded hosted family: OpenAI Responses `web_search`
with the exact canonical declaration, `max_tool_calls`, `store=false`,
stateless execution, OpenAI routing, explicit per-key and per-route
`external_tool_fenced` policy, finite limits, and configured per-call pricing.
Admission occurs before Redis, PostgreSQL mutation, or provider forwarding.
PostgreSQL reserves the key's full remaining balance, permits one bounded
overrun, and clears the fence only after authoritative usage and call evidence
are finalized. Unknown outcomes keep the reservation in a durable hold for
manual reconciliation. Streaming holds terminal completion until the same
evidence and accounting boundary succeeds.

Client function/custom tools remain client-operated and independent; Codex
local tools cannot be combined with hosted tools in one request. OpenRouter,
remote MCP/connectors, URL fetch, domain/location/source controls, background
state, and every other hosted family remain denied.

## Explicit Unsupported Fields For RC2

RC2 must reject these before provider forwarding unless a later contract updates
the support matrix:

- `background=true`
- streaming `previous_response_id`
- `conversation`
- MCP/connectors
- response cancellation
- response listing
- image generation
- computer use
- shell or hosted patch/application tools

## Required Tests

The local/stored Responses foundation is implemented with:

- request policy unit tests;
- route capability unit tests;
- provider adapter tests for OpenAI and OpenRouter Responses forwarding;
- endpoint allowlist and pipeline-ordering tests;
- pinned OpenCode 1.19.3 Responses client-module unit and PostgreSQL no-side-effect tests;
- PostgreSQL-backed mocked official OpenAI Python client E2E coverage.

Broader hosted-tool, background, and streaming
stateful Responses support remains future work until these are present and
green:

- PostgreSQL quota/accounting integration tests;
- bounded-overrun tests;
- tool allowlist tests;
- unsupported stateful/background field tests;
- streaming tests if Responses streaming is implemented;
- mocked official OpenAI Python client E2E tests;
- mocked OpenRouter E2E tests;
- dashboard key/template policy tests;
- Playwright browser smoke update;
- Docker/CI green.

## Reference Docs Checked For This Contract

- OpenAI Responses API reference:
  <https://platform.openai.com/docs/api-reference/responses>
- OpenAI tools guide:
  <https://developers.openai.com/api/docs/guides/tools>
- OpenAI web search tool guide:
  <https://platform.openai.com/docs/guides/tools-web-search>
- OpenAI file search tool guide:
  <https://platform.openai.com/docs/guides/tools-file-search>
- OpenRouter Responses API beta:
  <https://openrouter.ai/docs/api-reference/responses-api/overview>
- OpenRouter Responses create endpoint:
  <https://openrouter.ai/docs/api/api-reference/responses/create-responses>
## External-tool accounting hold boundary

Responses provider-hosted external-tool forwarding is not enabled by the
accounting hold foundation. Missing or ambiguous final cost remains held and
reserved for explicit operator reconciliation.

## Qwen Local coding compatibility continuation

The packaged 0.162 profile is now revision **8**. Engine changes are version
owned: revision 4 permits schema property-map labels such as `secret` while
still recursively checking their values for provider authority; revision 5
adds only the custom grammar tool `functions.apply_patch` through declaration,
streaming, and replay; revision 6 accepts bounded Local visible reasoning SSE
with omitted `output_index` and empty encrypted content; revision 7 permits
that same empty-ciphertext visible reasoning in continuation input. An empty
ciphertext never creates an encrypted-replay reference or authorization.
Revision 8 accepts sparse Local function-argument deltas and bounded argument
done events tied to the active declared call, with exact argument matching and
duplicate/late-event rejection. Existing visible-text shape, size, capability,
and opaque replay checks remain.
Ordinary Responses and older client modules keep their own policies.

These semantics require the updated engine; editing profile DATA alone cannot
install them. No database migration is needed. Upgrade key pins explicitly;
see the [Qwen runbook](runbooks/codex-qwen38.md),
[clean client examples](../examples/codex/qwen38-27b/README.md), and
[bounded verification record](verification/codex-qwen38-live-smoke.md).

## Codex declaration-history foundation (objective 226)

The shared pure lifecycle helper
(``modules/codex_tool_history.py``) and its source-derived wire
contract for pinned Codex ``rust-v0.167.1`` are recorded in the
[2026-11-16 verification record](verification/2026-11-16-codex-tool-history.md).
This round changes no HTTP acceptance, frozen profile, or accounting
behavior; gateway and adapter integration are staged for later
same-PR rounds.

## OpenCode 1.19.3 Responses client profile (objective 228-a)

Pinned native OpenCode Responses support is a separate authenticated
client module, `opencode_1193_responses` (module id
`opencode-1.19.3-responses-v1`, engine version `1`), bound to one packaged
profile document under
`modules/clients/profiles/opencode-1.19.3-responses.json` (fixture digest
`592c5d1baa7aa3a805320411f3f961521ba72b30cc34cafe01cb755ddf69f0ff`). The
profile DATA records the reviewed client identity — OpenCode 1.19.3
(source tag `v1.19.3`, source commit
`e3c4eb242585dcd77be1a867391b7c25fd47ce52`), `@ai-sdk/openai` 3.0.88,
Responses wire API — and a frozen dialect: reasoning efforts
`minimal`…`xhigh`, the nine bounded local tool names `bash`, `edit`,
`glob`, `grep`, `read`, `skill`, `task`, `todowrite`, `write`, and bounded
declaration limits. The profile ships as validated DATA, not as a Python
tool-name inventory; see the [module architecture
description](module-architecture.md).

The module is selected ONLY from the authenticated server-side key
metadata tuple `metadata_json.responses_policy.client_module` (`{id,
version, fixture_sha256}`). An absent or `null` pin keeps the default
Responses module unchanged; a present malformed, unknown, stale, or
digest-mismatched pin fails closed (`client_module_metadata_invalid`,
`unsupported_client_module`, or `client_module_fixture_mismatch`) before
admission — a present-but-`null` digest is rejected as a fixture mismatch.
Headers, model names, and request metadata never select a module. Pin
changes are data-only: new document bytes with a new digest, a re-pinned
operator key, and process restart; the module introduces no database
migration and no engine upgrade.

The normalized main first-turn body is the exact captured shape and is
streaming-only: the top-level field set is exactly `{include, input,
max_output_tokens, model, reasoning, store, stream, tool_choice, tools}`;
`stream` must be `true` (a `false` value is denied with
`opencode_1193_field_shape`), `store` must be `false`, `tool_choice` must
be `"auto"`, `include` is limited to `reasoning.encrypted_content`, input
roles are `developer`/`user` (sent without a type field), and `tools` is
the flat function declaration list drawn from the nine bounded names,
each declaration carrying a `strict` boolean whose value is preserved
upstream, not coerced (both boolean values are accepted — the pinned
native diagnostic observed `false`, while `true` is accepted and tested
synthetically; non-boolean, null, or omitted values are denied).
`reasoning` is exactly
`{"effort": <minimal|low|medium|high|xhigh>}`; `max_output_tokens` is an
integer `1..1,048,576` (captured first turn: `32000`, a captured
observation, not a hard cap). Tool declarations are flat: at most 32
declarations, descriptions at most 20,000 bytes by module DATA and
further capped by the shared deployment setting
`RESPONSES_MAX_FUNCTION_TOOL_DESCRIPTION_BYTES` (default `4096`; the 228
task Gateway ran at the operator-set `8192`, never a widened default),
schema depth at most 8, at most 64 properties, declarations at most
65,536 bytes; tool-call ids are 1..128 characters and arguments at most
65,536 bytes. No per-request relaxation exists. The 9-field set is the
main request shape only: the qualified auto-title auxiliary and
compaction summary requests are the 7-field streamed tool-less variant
(`include`, `input`, `max_output_tokens`, `model`, `reasoning`, `store`,
`stream`; no `tools`/`tool_choice`), and continuation turns replay
assistant text and reasoning as typeless input items — all observed in
the six passing 228-c loopback cases recorded in the consolidated
verification record below.

The module pairs only with the two named server transports `openai` and
`openai-compatible`; the signed Local Coding server module and every other
server module are rejected. A key/route pair that is not one of the named
pairs is denied `400 incompatible_client_server_pair` before forwarding,
at both input-token counting and create. Pairing is compatibility data,
not an endpoint, route, provider, capability, pricing, or authority grant.

The pinned SDK replays `function_call` / `function_call_output` and
encrypted reasoning items without item IDs or statuses, so the module opts
into the `allow_idless_encrypted_reasoning` policy flag (default `False`
in every other policy spec) and the owned ciphertext-derived reference
path: a domain-separated v3 digest
(`slaif-codex-replay:v3:reasoning:{len}:{ciphertext}`) of the bounded
ciphertext (non-empty, at most 1,048,576 bytes, immediate memory only),
stored as an HMAC-only reference. Function-call replay keeps the existing
call-digest path. References persist only after successful finalized
output; the binding differs by kind. Function-call references are
portable same-key references (bound to the same key, item kind, call,
and tool name, not to a specific route/provider/model), while reasoning
v3 references are bound to the same key and route/provider/model. No
fabricated protocol IDs, no raw reasoning content, and no schema change
are introduced; duplicate identical ciphers in one request,
missing/empty/oversized ciphertext, id-present reasoning carrying a
ciphertext, altered, foreign, or stale references, and route/provider/model
mismatch are denied. Present invalid IDs and any issued-ID/ciphertext
association keep their existing denials, and the legacy Codex and default
presets, including the legacy digest bytes, are unchanged. See the
[security model boundary](security-model.md).

Streaming tool round-trips under this profile validate the standard
function-argument stream (argument deltas and the argument closure
event) on **both** named server pairs. Where output-index strictness is
enabled (both native pairs), every supplied `output_index` must equal
the index registered for that `item_id` during its item lifecycle;
unregistered, orphaned, conflicting, or contradictory positions are
denied. Missing-position derivation (repairing an omitted
`output_index` on argument delta/closure events) is active only on the
`openai-compatible` pair and is off by default; it normalizes positions
and grants no event permission to any other profile. The closure event
itself is accepted only because this module's client policy declares
`allow_function_arguments_done` (`true` here, `false` everywhere
else); the legacy sparse-function paths and their default-`false`
contracts are unchanged. This closure support is source-traced
lifecycle consistency, not observed capture: the pinned SDK schema
carries no explicit argument-closure branch, and the only
live-observed defect was a missing-index argument delta.

The pinned OpenCode 1.19.3 SDK also replays an id-less empty visible
reasoning placeholder verbatim in turn-N input; the qualified
openai-compatible backend rejects that exact canonical item. For the
**create** request of this profile only, the gateway omits ONLY that
exact placeholder (`{"type":"reasoning","summary":[],
"encrypted_content":""}`) from the forwarded body copy and deducts its
canonical bytes from the create input estimate before rounding. The
input-token-count and compact builders keep the full history bytes and
their existing denials unchanged, and validation, resource accounting,
ownership, and HMAC/replay authority always cover the complete
history.

The gateway-side strict zero-retry forwarding rule is a gateway policy,
not a promise about native client behavior. The pinned OpenCode session
hardcodes a bounded native retry policy (`RETRY_MAX_RETRIES=5`, no
override parameter) above an SDK default of zero retries, so zero native
HTTP retries must never be claimed for this profile; the 227-c
human-authorized bounded LAN qualification (Chat profiles) is executed
historical evidence whose documented stock-retry exception applied to that
execution only. The standing, separately approved bounded 228 LAN plan for
this Responses module (human-approved; execution gated on the root
CI/setup review of the frozen candidate, not a new human decision)
explicitly allows stock native retries as a plan term.

The 228-b streaming-gap ruling is resolved: L1/L3 are implemented
(lifecycle dispatch independent of a non-empty tool count; the tool-event
flag plus the exact active `(functions, name, function)` set gates new
tool execution), L2 is intentionally not implemented (a fake-added
`response_id` is not client-wire authority; the shared strict
`_only_fields` check is not relaxed; the loopback fake no longer emits an
artificial `response_id`), and the pinned-SDK required output/content
indexes are enforced on the selected profile with legacy validators
unchanged. Six pinned OpenCode 1.19.3 loopback cases pass through the
actual task Gateway and real PostgreSQL against the separate loopback
upstream fake.

This profile's preprotected obligations are complete: the mock half
passed (six pinned OpenCode 1.19.3 loopback cases through the actual task
Gateway and real PostgreSQL), and the bounded LAN half and the protected
live-qualification gate are RUN — LAN4 PASSED on 2026-11-25 at the final
candidate `28d3fbd9` (app tree `aacd71af…`, all CI green): one
root-dispatched actual client tool loop, 32.197 s / exit 0, final 32 B
byte-exact, one completed read with matching call-ID and result marker,
three HTTP 200 FINALIZED requests (14,872 tokens / EUR 0.014872 at the
task pricing), all auth canaries clean. The mock half remains loopback
fake-upstream evidence (mock-secret auth, mock route `slaif-228b-mock`
/ model `opencode228b`; mock usage is not settlement evidence), the live
half stays bounded (one tool-loop run per dispatch, key caps 6 -> 12
-> 14, token/cost/time ceilings, ≤100 outer launches), and the module
still grants no production-certification claim; the Hermes/OpenCode
Chat behavior delivered in 227 is unchanged. Native installation and
configuration
provenance is recorded in the client dossier
[agentic-clients/opencode-1.19.3-responses-v1.md](agentic-clients/opencode-1.19.3-responses-v1.md)
and the [consolidated verification
record](verification/2026-11-23-opencode-responses-preprotected.md).

## Failure before and after streaming starts

The gateway defers HTTP response headers until the first validated public event
is available. A provider rejection or timeout before that point returns the
existing OpenAI-shaped non-2xx JSON response, preserving its mapped status and
error code. Admission, accounting and concurrency cleanup still run once.

After public output starts, the gateway cannot change the HTTP status. When the
provider has supplied a validated response ID, failure is emitted as a terminal
`response.failed` event with that same ID and a sequence number greater than
all observed provider events. Unknown IDs are never fabricated; without an ID,
the existing typed error event remains the fallback. Failures never create a
successful `response.completed`, `[DONE]`, or committed replay references.
Client disconnects close the producer and run existing shielded cleanup.

For gated Codex replay, tool lifecycle events and the following event tail are
held in memory until accounting and HMAC replay ownership commit. Reasoning
lifecycle events use the same barrier when encrypted replay is enabled.
Provider errors, missing/invalid terminal usage, cancellation, and persistence
failure discard the uncommitted tail; no completed replay item is delivered
without its durable authorization. The original order and event payloads are
preserved on success. Earlier text and text-only streams remain incremental.
State-free SSE comments keep active buffered generations observable.

An output-limited terminal with completed tools remains an accounted partial
response. An unfinished replayable item instead produces
`responses_codex_replay_item_incomplete` after actual-usage settlement, without
exposing that item. A disconnect after commit does not settle usage twice.
See [delivery buffer configuration](configuration.md#codex-replay-delivery-barrier).
Existing orphaned history requires rewinding before the failed turn; this
change does not fabricate ownership records or broaden replay acceptance.

The native-vLLM transport requires complete function-call arguments to be JSON
objects. Invalid, duplicate-key, nonfinite, scalar or truncated arguments are
rejected before marking a call complete or replaying it upstream. Malformed
historical arguments return a fixed HTTP-400 error directing the client to a
new conversation or to rewind before the interrupted call. History is never
silently removed or repaired. These transport fixes require no key changes or
compatibility-pin migration.

See [stream-failure verification](verification/2026-10-20-responses-stream-failures.md).

Parallel-history verification and unchanged-key deployment evidence are recorded
in [the follow-up report](verification/2026-10-20-parallel-tool-replay.md).


The opt-in correction for encoded image estimates and bounded native-vLLM
Chat video input is described in [media input estimation](media-input-estimation.md).
Existing generic/unknown provider video behavior remains fail-closed; this
exception does not enable video generation or direct Codex video input.

The separately versioned Codex 0.164.0 revision-14 preset adds the observed
`clock`/`collaboration` and exact `mcp__codex_worktrees` namespaces plus the
exact `functions.exec` custom grammar declaration. Native-vLLM transports approved custom strings through one bounded
JSON `input` wrapper, preserving replay and streaming linkage without executing
the text. Independent key/route capabilities remain required; only A100 is
selected for the scoped live check. See
[the preset contract](client-compatibility-presets.md#codex-01640-declaration-compatibility)
and [the bounded verification record](verification/2026-10-23-codex-0164.md).

The separately versioned Codex 0.167.0 revision-15 preset retains revision 14
and adds the exact `mcp__codex_tui` built-in namespace. All capability, replay,
transport, admission and accounting boundaries remain unchanged. External-file
promotion requires restart and audited active-key pin migration, without key
rotation or quota changes. See the
[preset contract](client-compatibility-presets.md#codex-01670-declaration-compatibility)
and [bounded verification](verification/2026-11-10-codex-0167.md).

### Output-limit clipping and matching reservations

Responses create preserves smaller explicit `max_output_tokens`, clips larger
positive values to the applicable gateway ceiling, and injects a configured
default only for omitted/null values. Gated Codex uses the lower of route and
operator maxima. Pricing, rate admission, context checks and quota reservation
use the effective forwarded output budget. The original client request remains
in policy facts, not as a larger charge or reservation. Compact accepts no
output-token parameter and reserves its configured compact default, capped
at applicable maxima, rather than the create-route maximum. Malformed values,
input/context limits, capabilities and final provider-usage accounting are
unchanged. No key rotation, schema migration, or preset-pin change is required.


### Visible reasoning is not an opaque replay reference

A policy-validated reasoning item whose `encrypted_content` is absent, null,
or an accepted empty string is visible conversation content. An optional `id`
does not turn it into an opaque reference. Both legacy and positional-history
candidate extraction therefore exclude these items from HMAC ownership lookup,
consistent with the streaming path, which never persists encrypted-replay
references for visible reasoning. The existing content shape, size, capability,
and input-accounting checks still apply.

The request detector and qualified visible-reasoning stream validator use the
same distinction: absent, null, and empty-string ciphertext do not activate
opaque replay. A retained empty marker from one backend must not cause another
backend's null marker to be rejected when reasoning completes. For profiles
that explicitly enable bounded visible reasoning, the completed item remains
visible even when other history has enabled encrypted replay; its content,
identifier, status and lifecycle bounds still apply. Malformed ciphertext
types are rejected, and visible items never create opaque replay references.
The original input and output representations are preserved.

This permits changing between allowed model routes with retained visible
reasoning, including the V100/llama.cpp empty-string and A100/vLLM null
representations. SDK/PostgreSQL regressions exercise both switch directions
and switching back, using mocked provider HTTP. Individual route smoke tests
alone do not establish this mixed-history behavior.

Nonempty encrypted reasoning, compaction, and tool-call references retain their
existing ownership and route checks. This classification repair can unblock a
conversation rejected solely because visible reasoning was misclassified; it
cannot recover genuinely missing encrypted or tool references. No schema,
key rotation, compatibility-profile migration, or history editing is required.

### Optional Codex tool-result identities

The explicitly selected positional-history feature (shipped
`codex-0.167.1`, revision 16) accepts optional `name` on function and custom
tool outputs, and optional `namespace` on function outputs. These fields
are already present in the pinned upstream
[`ResponseItem` protocol](https://github.com/openai/codex/blob/rust-v0.167.1/codex-rs/protocol/src/models.rs).
Absent or null identities are accepted. Non-null values must be non-empty
strings within the existing tool-name byte limits. For call-linked results
they must match the exact preceding call's historical binding. A later declaration, removal, or
same-name tool in another namespace cannot rebind a result. Custom outputs
do not accept `namespace` in this pinned contract.

Accepted fields remain transient history, are included in input accounting,
and grant no declaration, execution, or replay authority. Call-ID, ordering,
kind, uniqueness, capability, and same-key replay-ownership checks still
apply to call-linked results. Preserve transports retain these fields; native and portable vLLM
codecs translate a supplied result name to the matching call's wire name
and remove its separately represented namespace. They do not invent an
omitted name. Ordinary Responses and frozen profiles without the feature
retain their existing strict output-field sets.

This corrects an engine omission in revision 16 support. Rebuild and drain/
restart all API and worker processes; no schema, preset digest, key rotation,
or key-pin migration is required. It resolves a field-only rejection such as
`input[322].name`; it does not recover genuinely missing replay references.

### Named client context without a tool call

The same revision-16 feature accepts a distinct source-derived shape:
`function_call_output` with a bounded non-empty `name` and an absent/null
`call_id`. Codex's pinned
[`AdditionalContextToolOutput`](https://github.com/openai/codex/blob/rust-v0.167.1/codex-rs/context-fragments/src/additional_context.rs)
uses this for client-authored context, with an optional namespace. It has no
preceding model call. Codex also retains such named context across compaction
in [`is_retained_tool_output`](https://github.com/openai/codex/blob/rust-v0.167.1/codex-rs/core/src/compact_retained_tool_outputs.rs).

After validating the existing field/text/image bounds and duplicate IDs, the
gateway represents this information as an ordinary `user` message at the
same position. Its first text part labels it `Codex client context` with a
JSON-encoded name/namespace; subsequent parts preserve the original text or
validated images in order. There is no fabricated call ID, tool declaration,
tool execution, replay reference, or system/developer role. This shared
normalization applies before transport preparation, so vLLM, llama.cpp and
preserve/portable transports receive the same ordinary context data and
account for the forwarded representation. The canonical source request is
not mutated. Request-wide resource limits and independent image gates remain.

Context-only requests still require all three Codex envelope/client-tool/
streaming-event grants on both key and route. Named context can coexist with
pending calls but cannot resolve one; real results keep exact call-ID, kind,
identity, ordering and same-key ownership checks. Empty/malformed call IDs
are rejected rather than treated as context. Custom outputs still require
their call IDs. Anonymous call-free outputs are rejected. Optional null
output IDs in this profile are inert, as omitted IDs are.

This covers Responses create and already-gated Codex compaction; the ordinary
input-token-count contract is unchanged. Frozen profiles and ordinary
Responses remain strict. Rebuild/drain/restart the engine; no preset digest,
key material, key-pin, schema, route setting or quota change is required.

### Interrupted positional tool history

The explicit `positional_updates` history mode (shipped revision-16 preset)
accepts `call -> user message -> matching result` history. A user can steer or
interrupt a running tool before Codex records its cancellation result. Multiple
user messages and pending calls are allowed, but every call must still have
exactly one later result of the correct kind and identity in the same request.
The gateway preserves chronological order; it never moves a result, discards
input, fabricates completion, or treats words such as "aborted by user" as
authority. Ordinary system/developer instructions and compaction remain pending
call boundaries. The named-context exception remains unchanged.

Call/result IDs remain bounded and unique, declaration-at-call bindings remain
immutable, and replay still requires the existing same-key HMAC ownership
verification before admission/provider work. Missing, orphan, duplicate,
wrong-kind, and result-before-call histories remain rejected. Profiles without
the positional feature and ordinary Responses keep their existing behavior.

This engine correction needs no preset revision/digest, key rotation/pin,
schema, route or quota change. It does not recover missing replay references.
Evidence covers synthetic sequencing and adapter-consumer tests plus real
PostgreSQL replay/accounting with mocked provider HTTP; it is not a broader
Codex or live-backend qualification claim.

Schema 2 Codex compatibility profiles can set `client_metadata_keys` to an
explicit list of up to 32 unique lowercase ASCII names (at most 64 bytes each,
starting with a letter, with digits, underscores and hyphens allowed). The
gateway derives the count limit from this list. Omission preserves the
historical allowlist, and an empty list accepts only an empty metadata object.
Value and aggregate byte limits still apply. The gateway drops approved
metadata before forwarding. The list participates in the profile digest.

The HTTP Responses request builder in Codex 0.179.0 uses these names, including
optional subagent and parent-turn fields:

```json
{
  "client_metadata_keys": [
    "x-codex-installation-id",
    "originator",
    "session_id",
    "thread_id",
    "x-codex-window-id",
    "turn_id",
    "x-openai-subagent",
    "x-codex-parent-thread-id",
    "parent_turn_id",
    "root_turn_id",
    "x-codex-turn-metadata"
  ]
}
```

This list describes the HTTP metadata envelope. Other parts of the client
protocol require separate qualification before deploying a new profile pin.
