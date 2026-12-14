# OpenAI Compatibility

The route editor's **Enable Codex** control configures explicit access through
the existing generic upstream adapter; it does not confer model qualification
or key permissions. It reuses imported pricing, preserves advanced accounting,
and can restore its managed settings. The generic function-tool preset and
credential separation are described in the [dashboard workflow](upstream-llm-adapter.md#enable-codex-from-the-dashboard).

> **Authority:** Current OpenAI-shaped request, response, SSE, and error contract
> **Boundary:** Compatibility applies only to explicitly supported endpoints and fields

This gateway is OpenAI-compatible for the endpoint set implemented in this repository. It is not a full OpenAI platform clone.

Ordinary Responses remains strict. Optional Codex metadata vocabulary and bounded
parser settings are selected by an external, digest-bound JSON preset, behind
the independent core gates. See [client compatibility presets](client-compatibility-presets.md).

## Generic backend conformance status

Objective 020 records generic `openai_compatible` Chat Completions and
stateless Responses coverage as `mocked_conformance`. The evidence uses
mocked upstreams plus official OpenAI-client and disposable-PostgreSQL gateway
matrix tests. It proves routing, secret isolation, request boundary,
forwarding, and accounting contract; it is not a live vLLM, Qwen, or Codex
qualification. Named live targets are owned by Objectives 022–023.

For the maintainer-locked RC2 target, including the bounded Realtime
client-secret slice that is now implemented and the remaining deferred
Realtime sub-surfaces, see [`rc2-feature-scope.md`](rc2-feature-scope.md). A
green verification harness proves the implemented surface is clean; it does
not prove feature-full RC2 beyond the exact subset documented here.

Clients use standard OpenAI client configuration only:

```bash
export OPENAI_API_KEY="sk-slaif-..."
export OPENAI_BASE_URL="https://api.ulfe.slaif.si/v1"
```

The official OpenAI Python client E2E matrix (54 tests in `tests/e2e/`) is
qualified under the dev/test pin `openai==3.14.1` per the dated record
[`verification/2026-09-17-openai-sdk-3141-requalification.md`](verification/2026-09-17-openai-sdk-3141-requalification.md).
That qualification is mocked-upstream evidence on disposable PostgreSQL, not
a real-provider run.

The key in `OPENAI_API_KEY` is a gateway-issued key. It is not an upstream OpenAI or OpenRouter provider key. The server-side upstream OpenAI secret must use `OPENAI_UPSTREAM_API_KEY`; production validation rejects likely upstream provider keys placed in server `OPENAI_API_KEY`. The gateway authenticates the gateway key, applies policy and quota, resolves a provider route, and substitutes the real provider key server-side before forwarding.

The pinned Codex 0.147.0 / `gpt-5.6-sol` profile has a local-only gateway E2E
qualification using disposable PostgreSQL, private Redis, and a
numeric-loopback scripted provider. The local phase gate requires exact linked
exec/final-output evidence, complete Decimal component/native/EUR accounting,
unique interruption/provider-error privacy sentinels, strict canonical DB
targeting, and verified private profile modes. Its prepared real-OpenAI pilot
was not run, so this evidence does not change `real_provider_e2e=false` or
authorize a real provider call. See
[`codex-compatibility.md`](codex-compatibility.md) and the human-only
[bounded pilot runbook](runbooks/codex-openai-pilot.md).

## Endpoint Support

Ordinary Responses text streaming accepts bounded message and visible-reasoning
SSE lifecycles without artificial tool declarations or Codex identity. Tool
authority, replay ownership, usage/quota finalization and cancellation retain
their existing independent checks. Inert provider metadata remains unchanged.
See the [ordinary streaming contract](responses-compatibility.md#ordinary-text-and-visible-reasoning-streams)
for supported events, consistency checks, resource limits and evidence scope.

The explicitly selected Codex positional-history profile preserves
[interrupted tool history](responses-compatibility.md#interrupted-positional-tool-history)
when user input precedes an existing call's matching result. Exact linkage,
complete results and same-key replay ownership remain required. This does not
relax ordinary Responses or legacy client profiles.

| Endpoint | Status | Auth | Quota/accounting | Streaming | Test coverage |
| --- | --- | --- | --- | --- | --- |
| `GET /v1/models` | Implemented | Required | No usage charge; model visibility is filtered by key policy and enabled routes | Not applicable | Unit and integration coverage for model catalog visibility |
| `POST /v1/chat/completions` | Implemented | Required | PostgreSQL quota reservation before provider call; usage ledger finalization after provider response | Non-streaming and SSE streaming | Unit, integration, and mocked official OpenAI Python client E2E coverage |
| `POST /v1/completions` | Not implemented | Not applicable | Not implemented | Not implemented | Unsupported route/error behavior only; legacy endpoint support requires a separate endpoint, forwarding, accounting, pricing, and test slice |
| `POST /v1/responses` | Limited | Required | Ordinary requests use PostgreSQL quota reservation/finalization; the selected hosted web-search path uses an exclusive PostgreSQL full-balance fence, one admitted overrun, and a durable unknown-outcome hold | Non-streaming and typed SSE streaming for stateless requests; stored create, `previous_response_id`, and `conversation` are non-streaming only | Text-output foundation with string or bounded item input, gated image/file input-to-text, structured text formats, local/client-side tools, stored/owned lifecycle, and Conversations. The sole hosted exception is exact OpenAI Responses canonical `web_search`: stateless `store=false`, positive `max_tool_calls`, explicit `external_tool_fenced` standard-key policy, exactly matching `provider_web_search` OpenAI route, finite limits, configured per-call pricing, and overrun acknowledgement. Function/custom tool streaming, stateful hosted execution, OpenRouter hosted tools, every other hosted family, MCP/connectors, background, file IDs, `/v1/files`, audio input/output, image generation, file search/retrieval tools, and multimodal output are rejected |
| `POST /v1/responses/compact` | Limited | Required | PostgreSQL quota reservation before provider call; usage ledger finalization from provider usage | Non-streaming only | Bounded text-focused compaction with required input, optional instructions, string input or message arrays with `input_text`/`output_text` parts, explicit endpoint permission, `/v1/responses/compact` route/pricing, and `capabilities.responses.compact=true`. `previous_response_id`, conversations, tools, media inputs, streaming, background mode, and unknown fields are rejected. Compact input/output and encrypted compaction content are not stored |
| `GET /v1/responses/{response_id}` / `DELETE /v1/responses/{response_id}` | Limited | Required | No generation quota reservation or normal generation usage ledger row | Not applicable | Ownership-checked proxying for provider-stored Responses created through SLAIF. The gateway looks up a safe local response reference for the authenticated key before proxying; missing, non-owned, or deleted references return OpenAI-shaped 404. Response content is not stored locally |
| `GET /v1/responses/{response_id}/input_items` | Limited | Required | No generation quota reservation or normal generation usage ledger row | Not applicable | Ownership-checked proxying for input items from provider-stored Responses created through SLAIF. Requires explicit endpoint permission, an owned active local response reference, compatible provider/route metadata, and `capabilities.responses.list_input_items=true`. Input-item content is not stored locally |
| `POST /v1/conversations` / `POST /v1/conversations/{conversation_id}` / `GET /v1/conversations/{conversation_id}` / `DELETE /v1/conversations/{conversation_id}` | Limited | Required | No generation quota reservation or normal generation usage ledger row | Not applicable | Ownership-checked provider conversation reference foundation. Create persists only safe provider conversation reference metadata after a provider conversation object with an ID is returned. Update accepts metadata only, rebuilds a canonical provider payload from validated fields, and does not store or log metadata values locally. Retrieve/delete proxy only owned active local references |
| `POST /v1/conversations/{conversation_id}/items` / `GET /v1/conversations/{conversation_id}/items` / `GET /v1/conversations/{conversation_id}/items/{item_id}` / `DELETE /v1/conversations/{conversation_id}/items/{item_id}` | Limited | Required | No generation quota reservation or normal generation usage ledger row | Not applicable | Ownership-checked provider Conversation item proxying. Requires explicit item endpoint permission and an active same-key local conversation reference. Item create accepts bounded text message items only; list/retrieve support validated safe query params. SLAIF does not store or inspect item content |
| `POST /v1/audio/speech` | Implemented for bounded standalone speech subset | Required | PostgreSQL reservation before provider call; request-priced or bounded input-estimated finalization when provider usage is absent | Binary audio response; no SSE/Realtimes here | Unit, forwarding, pricing, and mocked official OpenAI Python client E2E coverage |
| `POST /v1/audio/transcriptions` | Implemented for bounded multipart transcription subset | Required | PostgreSQL reservation before provider call; provider usage authoritative when present; safe request-priced fallback only when configured | Non-streaming only | Unit, forwarding, pricing, and mocked official OpenAI Python client E2E coverage |
| `POST /v1/audio/translations` | Implemented for bounded multipart translation subset | Required | PostgreSQL reservation before provider call; provider usage authoritative when present; safe request-priced fallback only when configured | Non-streaming only | Unit, forwarding, pricing, and mocked official OpenAI Python client E2E coverage |
| `POST /v1/embeddings` | Implemented for bounded standalone embeddings subset | Required | PostgreSQL reservation before provider call; provider usage authoritative when present; safe estimated fallback when usage is absent | Non-streaming only | Unit, forwarding, pricing, and mocked official OpenAI Python client E2E coverage |
| `POST /v1/realtime/client_secrets` | Implemented for bounded WebRTC client-secret admission subset | Required | PostgreSQL reservation before provider call; provider usage authoritative when present; quota-limited keys fail closed unless the route explicitly accepts direct-provider exposure and has configured admission pricing; no hard actual-session-usage bound is claimed when usage is not observable | Non-streaming JSON control-plane response only; no server-side WebRTC/WebSocket proxying | Unit, forwarding, pricing, error-shape, and guarded mocked official OpenAI Python client E2E coverage |
| `POST /v1/realtime/calls` | Not implemented | Not applicable | Not implemented | Not implemented | Unsupported route/error behavior only |
| `POST /v1/realtime/transcription_sessions` | Not implemented | Not applicable | Not implemented | Not implemented | Unsupported route/error behavior only |
| Files endpoints | Not implemented | Not applicable | Not implemented | Not implemented | Unsupported route/error behavior only |
| Images endpoints | Not implemented | Not applicable | Not implemented | Not implemented | Unsupported route/error behavior only |
| Native Anthropic API | Not implemented | Not applicable | Not implemented | Not implemented | Anthropic-family model names are covered only through OpenRouter routes |

Unsupported `/v1` routes return OpenAI-shaped errors through the FastAPI error handlers. The gateway does not claim 100% OpenAI platform compatibility outside the rows marked implemented.

Standalone Audio API support is separate from Chat request-body audio. Current
RC2 support includes standalone `POST /v1/audio/speech`,
`POST /v1/audio/transcriptions`, `POST /v1/audio/translations`,
standalone `POST /v1/embeddings`, and the bounded browser/mobile Realtime
client-secret route `POST /v1/realtime/client_secrets`. OpenAI's current Realtime
docs and SDK state that a client secret can be used to create multiple sessions
until it expires, that a session may continue after expiry once started, and
that the client can later send `session.update` / per-response overrides. SLAIF
therefore treats quota-limited direct-provider client-secret issuance as an
explicitly accepted admission estimate, not as a hard actual-usage bound.
Realtime call helper
routes, server-side WebSocket proxying, transcription sessions, translation,
SIP, Responses audio, `/v1/files`, provider file IDs, and streaming Chat audio
remain unsupported. Embeddings input strings, token arrays, vectors,
instructions text, audio payloads, transcripts, raw SDP, raw event bodies, and
ephemeral client secrets are not stored or logged.

## Responses API Scope

`POST /v1/responses` has a narrow RC2 foundation and is constrained by
[`responses-compatibility.md`](responses-compatibility.md).

Current support is intentionally narrow:

- text-output `POST /v1/responses`, stateless by default with non-streaming
  stored create only when explicitly enabled;
- `input` as a string or bounded message/input item array;
- user-message `input_image` content parts with fully-qualified `http`/`https`
  URLs or configured base64 image data URLs when route/model metadata
  explicitly enables Responses image input;
- user-message `input_file` content parts with fully-qualified HTTPS file URLs
  or configured base64 file data URLs plus safe filenames when route/model
  metadata explicitly enables Responses file input;
- non-streaming JSON or typed SSE streaming when route/model metadata explicitly
  enables Responses streaming;
- non-streaming structured text output through `text.format` JSON object mode
  or bounded JSON schema when route/model metadata explicitly enables the
  matching Responses JSON-mode or structured-output capability;
- non-streaming local/client-side function tools when route/model metadata
  explicitly enables Responses function-tool capability;
- non-streaming local/client-side custom tools when route/model metadata
  explicitly enables Responses custom-tool capability;
- provider-reported `POST /v1/responses/input_tokens` counts for the same
  stateless local input subset when the key and route explicitly allow that
  endpoint and `capabilities.responses.input_token_count=true`;
- bounded non-streaming `POST /v1/responses/compact` text-focused compaction
  when the key and route explicitly allow that endpoint and
  `capabilities.responses.compact=true`;
- default-off per key;
- explicit endpoint, model, provider, route capability, and pricing policy;
- no `background=true`;
- non-streaming `store=true` only when the route explicitly enables stored
  Responses;
- non-streaming `previous_response_id` only for active locally recorded
  provider response IDs owned by the same gateway key and compatible with the
  resolved provider route;
- non-streaming `conversation` only for active locally recorded provider
  conversation IDs owned by the same gateway key and compatible with the
  resolved provider route;
- exact OpenAI canonical `web_search` only when the standard key and route match
  the bounded `external_tool_fenced` contract; no other hosted/provider-side
  tools and no OpenRouter hosted tools;
- no MCP/connectors;
- no `input_image.file_id`, `input_file.file_id`, `input_audio`, audio output,
  image generation, `/v1/files`, file search/retrieval tools, or multimodal
  output;
- owned response retrieve/delete/input-item listing only for locally referenced
  stored Responses;
- conversation create/retrieve/delete only as ownership-checked provider
  reference proxy calls with no local conversation item content storage;
- no response cancel/list endpoints.

`/v1/responses/input_tokens` returns the provider's official
`{"object":"response.input_tokens","input_tokens":...}` shape. It does not
create a Response, inject output-token defaults, reserve generation quota, or
write a normal generation usage ledger row. It rejects `stream`, `store`,
`max_output_tokens`, stateful fields, hosted tools, audio, file IDs, and the
other unsupported Responses surfaces listed above.

Stored Responses are supported only for non-streaming `POST /v1/responses`
with explicit `store=true` and `capabilities.responses.stored_responses=true`.
After a successful provider response with an ID, SLAIF stores only safe
reference metadata needed for ownership and provider routing. `GET` and
`DELETE /v1/responses/{response_id}` require explicit key endpoint permission
and an active local reference owned by the same gateway key before any upstream
proxy call occurs. `GET /v1/responses/{response_id}/input_items` follows the
same ownership check and additionally requires
`capabilities.responses.list_input_items=true` on the stored route. SLAIF does
not store prompts, completions, input-item content, raw bodies, tool payloads,
image/file URLs, media payloads, or provider secrets for this lifecycle.
`POST /v1/responses/compact` is separate from create. It requires explicit
`/v1/responses/compact` endpoint permission, endpoint-specific route/pricing,
and `capabilities.responses.compact=true`. It accepts only the bounded
text-focused compact subset and finalizes from provider usage; provider compact
responses without usage fail safely instead of becoming zero-cost successes.
SLAIF does not store compact input, output, or encrypted compaction content.
`previous_response_id` on compact is deferred.

Non-streaming `previous_response_id` requires an active local response
reference owned by the same gateway key and a compatible provider route before
SLAIF forwards it upstream. Non-streaming `conversation` requires an active
local conversation reference owned by the same gateway key and a compatible
provider route before SLAIF forwards it upstream. Conversation update/item
endpoints, cancel, response list, compact `previous_response_id`, streaming
conversation, and streaming `previous_response_id` remain unsupported.

Responses streaming preserves typed provider events such as `response.created`,
`response.output_text.delta`, `response.completed`, and safe `error` events. It
does not translate Responses streams into Chat Completions chunk objects. Final
streaming accounting uses provider usage from the completed response event;
`response.completed` is held until that finalization succeeds. If a provider
also sends `data: [DONE]`, SLAIF does not forward it as a normal success marker
before finalization. Missing final usage is not treated as zero cost.

On the exact version-4 `codex-0.149-responses-v1 -> local-coding-v1` pair,
streaming also accepts the reviewed zero-argument function closure: an eligible
top-level function may complete with `arguments=""` after its added item
without a function-argument delta or `arguments.done`. This is a request-
derived pair-local exception; ordinary Responses, other clients/pairs, and
functions with parameters retain the strict delta/done lifecycle. Provider
events are not synthesized or rewritten, and final accounting/replay
ownership remains unchanged.

Responses live-burn monitoring is implemented for the supported stateless
text-output Responses streaming subset. As documented in
[`streaming-live-burn-margin.md`](streaming-live-burn-margin.md), SLAIF counts
safe `response.output_text.delta` text only, discards the text after counting,
and may intentionally stop the upstream stream when the estimated request cost
or token burn crosses the key's configured Responses streaming live-burn
cutoff. The threshold-crossing delta is withheld rather than forwarded as
unmetered overrun. Provider final usage remains authoritative when it arrives
before an abort; missing final usage, provider error after observed output, and
client disconnect after observed output are finalized as estimated interrupted
usage instead of zero-cost success. This does not enable
background mode, cancel, response listing, Responses audio, or stateful
streaming with `store=true`, `previous_response_id`, or `conversation`.

Responses structured text output is not a tool and does not add a separate
billing category. JSON schemas are capped, forwarded only under
`text.format`, included in the admission-time input estimate, and not stored or
logged. Structured `stream=true` requests are rejected in this slice; plain text
Responses streaming remains unchanged.

Responses input item arrays support stateless message input:
`role` `user`, `assistant`, `system`, or `developer` with non-empty string
content, or `type: "message"` with `input_text` content parts. User-message
content arrays may include `input_image` parts with an `image_url` string and
optional `detail` (`auto`, `low`, `high`, or SDK-supported `original`) only
when the route explicitly sets `capabilities.responses.image_input=true`.
SLAIF forwards validated image URLs/data URLs without fetching, pixel decoding,
rewriting, storing, or logging them. An explicit route image-geometry policy
may inspect a bounded inline image header for admission estimation, retaining
the fixed budget for unknown or remote sources; see
[media input estimation](media-input-estimation.md). User-message content arrays may include
`input_file` parts with an HTTPS `file_url` or inline `filename` plus
`file_data` data URL only when the route explicitly sets
`capabilities.responses.file_input=true`. SLAIF does not fetch file URLs,
parse, OCR, index, extract text from, store, or log file URLs, filenames, data
URLs, or base64 payloads. Function-call items, reasoning/stateful items,
hosted-tool items, `input_image.file_id`, `input_file.file_id`, and
`input_audio` remain rejected. String-only `function_call_output` input items
are supported as ordinary stateless input for local function-tool follow-up
requests; string-only `custom_tool_call_output` items are supported as ordinary
stateless input for caller-managed custom-tool follow-up requests. Media tool
outputs remain rejected. Input arrays use ordinary input-token estimation and
provider usage finalization; no prompt/input text, image payload, or file
payload is stored or logged.

Responses local function tools are supported only as caller-side model intent:
SLAIF forwards bounded `type=function` definitions and preserves provider
function-call output items, but it does not execute functions or add special
tool billing. The feature requires explicit
`capabilities.responses.function_tools=true`; Responses text permission and
Chat Completions function-tool permission do not imply it. Function-tool
streaming is intentionally unsupported in this slice. Hosted tools, web search,
file search, code interpreter, MCP/connectors, computer use, image generation,
and tool search remain rejected.

Responses local custom tools are supported only as caller-side model intent:
SLAIF forwards bounded `type=custom` definitions with omitted format, explicit
text format, or grammar format using `lark`/`regex`, and preserves provider
custom-tool call items. It does not execute custom tools, inspect or store
generated custom-tool input, add special tool billing, or enable hosted
authority. The feature requires explicit
`capabilities.responses.custom_tools=true`; Responses text permission,
Responses function-tool permission, and Chat Completions custom-tool permission
do not imply it. Streaming custom tools are intentionally unsupported in this
slice. Output arrays/lists for `custom_tool_call_output` remain rejected because
Responses audio input and multimodal tool output remain unsupported.

Endpoint and model permission are separate from capability permission. A key
that is allowed to call `/v1/chat/completions` with a model is not thereby
allowed to use hosted/provider-side tools.

## Model Catalog Visibility

`GET /v1/models` returns an OpenAI-shaped list containing only enabled, visible route metadata allowed for the authenticated gateway key. The endpoint does not call upstream providers and does not create usage or quota records.

Model access follows the same key policy used by chat authorization:

- `allow_all_models=true` exposes otherwise enabled and visible model routes.
- `allow_all_models=false` with a non-empty `allowed_models` list exposes only those allowed model IDs when they are otherwise enabled and visible.
- `allow_all_models=false` with an empty `allowed_models` list returns `{"object": "list", "data": []}`.

This avoids exposing local model catalog entries to keys that cannot use any model.

Admin key create/detail pages now use the same local policy-selector surface
for provider, endpoint, and route-backed model allow-lists. The selector reads
enabled local provider configs and enabled local route metadata only; it does
not fetch upstream provider catalogs. `/v1/models` stays separate from
model-backed generation endpoints in both the UI and the existing server-side
validation path.

Operators can seed first-run OpenAI Chat Completions metadata with:

```bash
slaif-gateway bootstrap openai-completions-catalog \
  --pricing-file local-openai-pricing.csv \
  --apply
```

The bootstrap command uses a curated in-repo catalog for `/v1/chat/completions`
only. It does not call OpenAI for discovery, does not fetch pricing, and does
not store provider key values. Legacy `/v1/completions` remains unsupported in
this repository state, so the command rejects `--include-legacy-completions`.
Responses API work is separate and out of scope for this command.

For current provider catalog refresh proposals, use the separate proposal-only
workflow in [`provider-catalog-proposals.md`](provider-catalog-proposals.md).
It compares official OpenAI docs, optional `GET /v1/models` availability, and
optional OpenAI-assisted cross-checks, then writes reviewed TSV proposal files
for the existing import preview commands. It uses
`OPENAI_ADMIN_DISCOVERY_API_KEY`, never `OPENAI_API_KEY`, and does not silently
update local route or pricing rows.
Seeded Chat Completions route rows include explicit `model_routes.capabilities`
metadata under the `chat_completions` key for text chat, streaming, local
function tools, local custom tools, legacy functions, JSON mode, structured outputs, logprobs, and
safe provider usage signals. Hosted tools, streaming audio output and broader media features,
non-default service tiers, and multiple choices are marked unsupported by
default. Image input to text output requires explicit `chat_image_inputs=true`
metadata; inline file input requires explicit `chat_file_inputs=true` metadata;
audio input to text output requires explicit `chat_audio_inputs=true`
metadata; non-streaming audio output requires explicit
`chat_audio_outputs=true` metadata plus configured audio-output pricing;
`n > 1` requires explicit `chat_multiple_choices=true` metadata.

## Chat Completions Request Fields

`ChatCompletionRequest` requires `model` and `messages`. The Pydantic schema
continues to preserve extra JSON-compatible fields during parsing so the
gateway can return OpenAI-shaped policy errors instead of silently dropping
client input. Before forwarding, however, the request policy now classifies
every top-level Chat Completions field through a fail-closed registry.

| Field or feature | Current behavior |
| --- | --- |
| `model` | Supported; route resolution later replaces it upstream with the resolved model |
| `messages` | Supported for string content and text content parts within configured count/byte caps; prompts/messages are not stored. User-message `image_url` parts are supported only when route metadata sets `chat_image_inputs=true`; user-message inline `file` parts are supported only when route metadata sets `chat_file_inputs=true`; user-message `input_audio` parts are supported only when route metadata sets `chat_audio_inputs=true` |
| `max_tokens` / `max_completion_tokens` | Gateway-mutated policy fields; validated, defaulted when absent, clipped down above hard limits, and rejected when ambiguous or malformed |
| `stream` / `stream_options` | Supported; streaming forces `stream_options.include_usage=true` |
| `tools` with `type=function` | Supported local/client-side tool intent within configured count/name/description/schema caps; schemas are forwarded and counted for input estimation |
| `tools` with `type=custom` | Supported only as local/client-side custom tool-call intent when the resolved route explicitly sets `chat_custom_tools=true`; SLAIF does not execute custom tools or police downstream application behavior. Custom tool definitions, format, and grammar are bounded, forwarded, and counted as ordinary input material |
| `functions` / `function_call` | Supported legacy local function fields within equivalent caps and counted for input estimation |
| `tool_choice` | Supported for local function choices and route-enabled named custom choices within configured name/shape caps; hosted/provider-side forced choices are rejected |
| `response_format` | Supported response-shaping field; `text`, `json_object`, and bounded `json_schema` shapes are accepted and counted |
| `metadata` | Supported only as a JSON object within configured key/count/byte caps; forwarded but not stored wholesale |
| `n` | Omitted or `1` works unchanged. `n > 1` is accepted only within `CHAT_MAX_CHOICES_PER_REQUEST` and only when the resolved route explicitly sets `chat_multiple_choices=true`; input is estimated once and possible output reservation is multiplied by `n` |
| `service_tier` | Omitted or `auto` is allowed; non-default values are rejected because pricing is not service-tier aware |
| `prediction` | Supported as a bounded JSON object and counted as provider-context input |
| `modalities` | `["text"]` is allowed for text output. `["text", "audio"]` is allowed only for non-streaming audio output when the route sets `chat_audio_outputs=true`, `audio` is valid, `n` is omitted/`1`, and audio-output pricing is configured |
| `image_url` message content parts | Supported for image input to text output only on user messages and only with `chat_image_inputs=true`; exact shape is `{ "type": "image_url", "image_url": { "url": "...", "detail"?: "auto" | "low" | "high" } }` |
| `file` message content parts | Supported for inline file input to text output only on user messages and only with `chat_file_inputs=true`; exact accepted first-slice shape is `{ "type": "file", "file": { "filename": "...", "file_data": "<base64>" } }`. Raw base64 is accepted by default; `data:<mime>;base64,...` is accepted only when `CHAT_ALLOW_FILE_DATA_URLS=true`. File IDs and file URLs are rejected |
| `input_audio` message content parts | Supported for audio input to text output only on user messages and only with `chat_audio_inputs=true`; exact accepted shape is `{ "type": "input_audio", "input_audio": { "data": "<base64>", "format": "wav" | "mp3" } }`. Audio data URLs and remote audio URLs are rejected in this PR |
| `audio` | Supported only as top-level non-streaming audio-output config with `modalities: ["text", "audio"]` and `{ "format": "wav" | "aac" | "mp3" | "flac" | "opus" | "pcm16", "voice": "alloy" | "ash" | "ballad" | "coral" | "echo" | "fable" | "nova" | "onyx" | "sage" | "shimmer" | "marin" | "cedar" }`. Custom voices, previous-audio assistant references, streaming audio output, and `n > 1` with audio output are rejected |
| Video/alternate image/file/audio content parts | Rejected until separate broader multimodal pricing and accounting support exists; upstream evidence and the safe implementation roadmap are recorded in [`chat-completions-multimodal-investigation.md`](chat-completions-multimodal-investigation.md) |
| `web_search_options` | Rejected for standard keys; trusted calibration may pass known hosted discovery markers under its bounded policy |
| `background`, `store=true`, `previous_response_id`, `conversation` | Rejected for Chat Completions; provider-side lifecycle/state features are not implemented on this endpoint |
| Operator-configured generation fields | `CHAT_COMPLETION_EXTENSIONS_JSON` can admit bounded, typed optional fields such as `chat_template_kwargs.enable_thinking` for exact generic provider slugs; values are validated, preserved, and counted before reservation. Core fields and authority cannot be overridden; wrong providers reject before forwarding. See [configuration](configuration.md#request-caps) |
| Unknown top-level fields | Rejected in standard and trusted-calibration modes with `unknown_chat_completion_field` unless explicitly described by the bounded operator generation-field policy |

Current request policy also rejects malformed or empty `messages`, too many or
oversized messages/text/image/file/audio parts, invalid image URLs or data URLs,
invalid image detail values, invalid file data, filenames, file IDs, file URLs,
invalid audio input data or formats, audio URLs, invalid audio-output
modalities/config/format/voice,
invalid scalar controls, invalid output-token
controls, input estimates over the configured hard input cap, non-object or
oversized `stream_options`, overlarge `stop`, `user`, `logit_bias`,
`metadata`, `prediction`, function-tool schema, and `response_format` schema
payloads, and invalid or over-cap Chat Completions `n` values. Rejection
messages name the field and problem without echoing raw messages, metadata
values, image URLs, image/file/input-audio/output-audio base64 data, audio
transcripts, filenames, file IDs, schemas, tool payloads, or request bodies.

Current Chat Completions capability policy allows local/client-side function
tools, route-enabled non-streaming local custom tools, route-enabled image
input to text output, route-enabled inline file input to text output, legacy
`functions` / `function_call`, non-streaming audio output behind route and
pricing gates, `response_format`, JSON mode, bounded multiple choices, and
ordinary streaming. SLAIF does not
police what a downstream application does
when it receives a local function-tool or custom-tool call from the model.
Hosted/provider-side tools are denied by default because there is no persisted
hosted-tool allowlist:
`web_search_options`, `web_search`, `web_search_preview`, `file_search`,
`code_interpreter`, `computer` / `computer_use`, `image_generation`,
`tool_search`, MCP/connectors, provider-side connector/authorization markers,
unknown tool types, `background=true`, `external_web_access`, and
search-specific Chat Completions models such as `gpt-5-search-api` are rejected
before Redis rate limiting, route resolution, pricing lookup, quota
reservation, or provider forwarding.

## Chat Completions Streaming Live-Burn Monitoring

`POST /v1/chat/completions` with `stream=true` supports per-key Streaming
Live-Burn Margin monitoring. Missing key metadata defaults to enabled
monitoring with zero margins:

```json
{
  "chat_streaming_live_burn": {
    "version": 1,
    "enabled": true,
    "cost_margin_eur": "0.000000000",
    "token_margin": 0
  }
}
```

Positive margins stop streams early before the quota boundary, zero margins
stop near the estimated boundary, and negative margins allow bounded estimated
overrun so the key may finish negative. If monitoring is disabled, stored
margins are ignored at runtime. Cost and token cutoffs are enforced
independently; the first crossed threshold stops the stream.

The live estimate uses the admission-time input token/cost estimate plus
visible generated Chat Completions stream deltas:

```text
choices[].delta.content
choices[].delta.tool_calls[].function.name
choices[].delta.tool_calls[].function.arguments
```

The gateway counts streamed text and discards it. It does not store or log
streamed chunks, prompts, completions, tool arguments, media payloads, raw
request bodies, or raw response bodies. Live estimates are provisional and not
invoice-grade billing truth. Final provider usage/cost remains authoritative
when available.

If a live-burn threshold is crossed, the gateway closes the upstream stream
when possible, emits an OpenAI-shaped SSE error with code
`streaming_live_burn_limit_exceeded`, and suppresses the normal successful
`[DONE]`. If provider final usage is unavailable because SLAIF intentionally
interrupted the stream, the request is recorded as estimated interrupted
accounting instead of normal zero-cost success. PostgreSQL remains the hard
quota/accounting source of truth; any Redis or in-memory live counters are
temporary operational state only.

Admin usage reporting and `slaif-gateway usage live-burn-summary` expose safe
Chat live-burn telemetry from usage ledger metadata for operators. This does
not change OpenAI client response shapes or Chat streaming enforcement
semantics, and it does not render streamed chunks, prompts, completions, tool
arguments, raw bodies, or raw live-burn metadata JSON.

Trusted calibration keys are the discovery exception. A trusted organizer/admin
key in `trusted_calibration_discovery` mode may pass routed Chat Completions
hosted-capability markers only when the local route metadata explicitly allows
the matching hosted capability, so SLAIF can observe safe usage metadata.
Normal keys keep the hosted-tool-deny behavior even if a route advertises
provider support. Calibration mode does not implement `/v1/responses` or
`/v1/completions`, does not create routes automatically, and still denies
external MCP/connectors, provider-side authorization, connector IDs, server
URLs, approval flows, and background/provider-state lifecycle features by
default.

Route/model capability metadata is a separate gate from key endpoint/model and
provider allowlists. After route resolution and before Redis rate limiting,
pricing lookup, PostgreSQL quota reservation, or provider forwarding, the
gateway checks the resolved route's `chat_completions` capability metadata
against the accepted request shape. Text chat, streaming, local function tools,
local custom tools, image input, legacy functions, JSON mode, structured
outputs, logprobs, reasoning controls, file input, audio input, and multiple choices must be allowed by
the route metadata when used.
A model allowlist
entry alone therefore does not imply permission to use those capabilities.
Existing routes that predate the capability block use a documented
compatibility fallback matching the previously supported Chat Completions
surface, but newly seeded and newly created Chat Completions routes receive
explicit metadata. Malformed or unknown `chat_completions` capability flags fail
closed.

Chat Completions input-token and cost pre-reservation uses a conservative local
estimate over message content plus serialized non-message provider-forwarded
object/list fields such as local function/custom `tools`, legacy `functions`, object-shaped
`tool_choice` / `function_call`, `response_format` JSON schemas,
`prediction`, `metadata`, `logit_bias`, and `stream_options`. Rejected unknown
or over-cap fields do not reach estimation or provider forwarding. Very large
tool/function/schema payloads may be rejected by explicit per-field caps before
the broader hard input-token cap is evaluated. The estimate is intentionally
conservative and may over-reserve; successful accounting still finalizes from
actual provider usage when available. This is Chat Completions remediation and
does not implement the Responses API.

Chat Completions custom tools use ordinary Chat Completions accounting only.
SLAIF adds no custom-tool billing category, pricing rule, execution fee, or
ledger cost column. Custom tool definitions and grammar can increase ordinary
input-token estimates; generated custom-tool input can increase ordinary output
tokens. If the downstream app later sends tool results back to the gateway,
that is a separate ordinary request.

Streaming custom tools are intentionally unsupported in this release. The
current installed official OpenAI Python SDK exposes non-streaming Chat
Completions custom tool request/response types, but its Chat Completions stream
chunk type only models function tool deltas. Requests with `stream=true` and
custom tools fail before provider forwarding.

Chat Completions image input to text output is implemented as the first narrow
multimodal slice. SLAIF supports remote `http`/`https` image URLs and base64
`data:image/png|jpeg|webp|gif;base64,...` image data URLs behind explicit
`chat_image_inputs=true` route capability and configured count/byte caps.
SLAIF does not fetch remote image URLs, decode image pixels, rewrite image
payloads, store or log image URLs/base64 data, infer exact image cost from
bytes, or enable image generation. Image input composes with streaming text
output, `n > 1`, local function tools, non-streaming custom tools,
`response_format`, and logprobs only when those features' own capabilities and
policies pass. Final accounting still uses provider usage/cost once.

Chat Completions inline file input to text output is implemented as the second
narrow multimodal slice. SLAIF supports user-message file parts with `filename`
and inline `file_data` only behind explicit `chat_file_inputs=true` route
capability and configured count/byte/type caps. Raw base64 file data is
accepted by default; data URLs are opt-in with MIME validation. SLAIF rejects
`file_id` until a Files API ownership/audit/cleanup policy exists, rejects file
URLs, does not fetch or upload files, does not store/log filenames or file
payloads, and does not infer exact file cost from bytes. File input composes
with streaming text output, `n > 1`, image input, local function tools,
non-streaming custom tools, `response_format`, and logprobs only when those
features' own capabilities and policies pass. Final accounting still uses
provider usage/cost once.

Chat Completions audio input to text output is implemented as the third narrow
multimodal slice. SLAIF supports user-message `input_audio` content parts with
raw base64 `data` and `format` `wav` or `mp3` behind explicit
`chat_audio_inputs=true` route capability and configured count/byte/format
caps. Audio data URLs and remote audio URLs are rejected, and SLAIF does not
fetch audio URLs, transcribe audio locally, store/log audio payloads or decoded
bytes, or infer exact audio cost from bytes or duration.
Audio input composes with streaming text output, `n > 1`, image input, inline
file input, local function tools, non-streaming custom tools,
`response_format`, and logprobs only when those features' own capabilities and
policies pass. Final accounting still uses provider usage/cost once.

Chat Completions audio output is implemented as a non-streaming first slice.
SLAIF accepts `modalities: ["text", "audio"]` plus top-level
`audio: {"format": ..., "voice": ...}` only when the route sets
`chat_audio_outputs=true` and the active pricing rule includes
`pricing_metadata.audio_output_price_per_1m`. Supported formats are `wav`,
`aac`, `mp3`, `flac`, `opus`, and `pcm16`; supported built-in voices are `alloy`,
`ash`, `ballad`, `coral`, `echo`, `fable`, `nova`, `onyx`, `sage`,
`shimmer`, `marin`, and `cedar`. Custom voices, previous-audio assistant
references, streaming audio output, and `n > 1` with audio output are rejected
in this PR. SLAIF forwards the provider response `choices[].message.audio`
object to the client, but does not store or log generated audio data,
transcripts, decoded audio bytes, prompts, completions, raw request bodies, or
raw response bodies. Final accounting uses provider usage/cost once; OpenAI
local pricing uses explicit audio-output token pricing metadata when provider
usage reports `completion_tokens_details.audio_tokens`, and OpenRouter
provider-reported cost remains authoritative when present. SLAIF does not infer
exact audio-output cost from bytes, transcript length, format, voice, or
duration. See
[`chat-completions-multimodal-investigation.md`](chat-completions-multimodal-investigation.md).

`n > 1` is supported as bounded multiple-choice Chat Completions only when the
resolved route explicitly sets `chat_multiple_choices=true`. The configured
gateway maximum is `CHAT_MAX_CHOICES_PER_REQUEST` (default `4`). The effective
max output-token control remains a per-choice request cap; admission-time
reservation and estimated output cost use `effective_max_output_tokens_per_choice
* n`. Input tokens and input cost are estimated once for the single request.
Final accounting uses provider-reported total usage or provider-reported cost
once and does not multiply `completion_tokens` or OpenRouter cost again by `n`.
One request remains one reservation and one usage-ledger event.

## Gateway-Mutated Fields

| Field | Behavior | Reason |
| --- | --- | --- |
| `model` | Replaced upstream with the resolved route `upstream_model` | Allows aliases and provider-specific model names while keeping client-facing model IDs stable |
| `max_completion_tokens` | Injected from `DEFAULT_MAX_OUTPUT_TOKENS` when both output-token fields are absent | Hard quota requires a bounded maximum output |
| `max_tokens` / `max_completion_tokens` | Rejected when both are present with different values; rejected when non-positive/malformed; valid values above `HARD_MAX_OUTPUT_TOKENS` are clipped to that ceiling | Avoid ambiguous quota estimation and enforce hard output caps |
| `stream_options.include_usage` | Forced to `true` for streaming requests, preserving other `stream_options` keys | Streaming accounting requires final provider usage metadata |
| Gateway-internal fields | Not sent upstream | Internal accounting, routing, and quota metadata never belongs in the provider body |

Non-streaming requests do not get `stream_options` injected unless the client supplied it. Streaming requests always forward `stream=true` and `stream_options.include_usage=true`.

## Request Pipeline

For `POST /v1/chat/completions`, the implemented order is:

1. Authenticate the gateway key from `Authorization: Bearer ...`.
2. Check endpoint allow-list policy.
3. Validate request shape with the permissive Chat Completions schema.
4. Apply request field policy, hosted-tool policy, request caps, and token caps,
   including serialized non-message provider-forwarded Chat Completions fields
   in the input estimate.
5. Resolve the model route/provider and enforce explicit route/model
   Chat Completions capability metadata.
6. Apply Redis operational rate limits when enabled.
7. Look up pricing and FX data.
8. Reserve PostgreSQL hard quota.
9. Forward to OpenAI or OpenRouter.
10. Parse provider usage.
11. Finalize or release accounting.
12. Record metrics, safe usage ledger metadata, and advisory Chat
    Completions usage-profile metadata when final usage is available.

Usage-profile rows are safe calibration-foundation metadata only. They do not
store prompts, completions, messages, raw request bodies, raw response bodies,
full provider URLs, tool schemas, tool arguments, tool results, raw
chain-of-thought, provider keys, gateway plaintext keys, token hashes,
encrypted payloads, nonces, password hashes, session tokens, or email bodies.
They are not invoice-grade provider billing truth and do not implement
`/v1/responses`.

Trusted calibration usage can be summarized from the CLI or admin dashboard to
preview strict participant policy values. The preview is advisory and
non-mutating: it does not create key templates, participant keys, or gateway key
policy changes, and it does not make additional provider calls.

Redis rate limiting is temporary operational throttling only. PostgreSQL remains authoritative for hard quota and usage accounting.
Chat Completions billing is an admission-time budget check plus post-call spend
accounting. It is not hard real-time spend interruption inside one upstream
call. If a request is admitted under the current balance, final provider usage
is still finalized even when the actual token or cost usage exceeds the
pre-call reservation. The usage ledger records safe `reservation_overrun`,
`token_reservation_overrun`, `cost_reservation_overrun`, `reserved_*`,
`actual_*`, and overrun-policy metadata. A finalized call may therefore leave a
key above its configured local limits or with a negative remaining balance;
subsequent calls are blocked by the normal PostgreSQL quota admission checks
until limits are raised, usage is reset, or the key otherwise becomes compliant
again.

Actual Chat Completions cost finalization uses safe component-aware metadata:
cached input tokens use `cached_input_price_per_1m` when available and otherwise
fall back to ordinary input pricing with reduced cost confidence; reasoning
tokens are treated as part of output tokens for current Chat Completions and use
`reasoning_price_per_1m` for the reasoning subset when configured, otherwise
ordinary output pricing with reduced confidence. OpenRouter provider-reported
cost is preferred for actual finalization when the provider returns a valid
non-negative cost and supported currency; the SLAIF-calculated cost is retained
as comparison metadata. OpenAI requests use SLAIF-calculated cost unless an
explicitly supported provider-reported cost path is added later. These values
are SLAIF local accounting assumptions, not provider invoice certification.

## Streaming Compatibility

Streaming Chat Completions use Server-Sent Events and are compatible with the official OpenAI Python client `stream=True` path in mocked E2E tests.

Implemented streaming behavior:

- The gateway returns `text/event-stream`.
- Provider SSE data chunks are forwarded as they arrive for accepted Chat
  Completions shapes, including plain text deltas, local `function`
  `tool_calls` deltas, `finish_reason="tool_calls"`, and OpenAI-compatible
  `logprobs` payloads when the provider sends them.
- Streaming requests with `response_format={"type":"json_object"}` or bounded
  `response_format={"type":"json_schema", ...}` are accepted by the same
  request policy as non-streaming requests. The gateway does not parse or store
  structured output content; provider chunks remain SSE data.
- Upstream streaming requests use `Accept: text/event-stream`.
- The gateway forces `stream_options.include_usage=true`.
- Final provider usage is required for successful streaming accounting finalization.
- The provider `[DONE]` event is held until finalization succeeds.
- Provider streaming error events are converted to safe OpenAI-shaped SSE error
  events or sanitized diagnostics; raw provider bodies, prompts, local tool
  argument fragments, schemas, and secrets are not returned from diagnostics.
- If final usage is missing, the gateway records a failed/incomplete accounting event, releases the reservation according to current policy, does not charge actual cost, emits a safe SSE error event, and does not emit a normal successful `[DONE]`.
- If the provider completed with usage but finalization fails after content was already delivered, the gateway leaves a durable provider-completed recovery row marked for reconciliation and does not treat the request as a zero-cost provider failure.
- Streaming Redis concurrency slots are heartbeated while the stream remains open and released in the generator cleanup path.

For the exact `codex-0.149-responses-v1` to `local-coding-v1` pair, raw
identity-encoded SSE bytes pass through a bounded incremental framer before
typed event validation. It supports LF/CRLF, split UTF-8 and delimiters,
multi-line `data:` joining, comments/ignored fields, final-event EOF dispatch,
and `[DONE]`. Static reviewed ceilings are 25,296,903-byte lines,
25,573,379-byte frames, 25,296,896-byte joined data, and 2,048 data segments;
overflow and malformed data become safe low-cardinality provider parse errors.
No raw stream content is stored, logged, or placed in client errors, and the
upstream response is closed promptly on failure or cancellation.

Unsupported streaming request features are the same as non-streaming Chat
Completions: hosted/provider-side tools, web search, custom tools,
audio output, non-default `service_tier`, background
or provider-state lifecycle fields, MCP/connectors, external web access, and
unknown top-level fields are rejected before provider forwarding.
Streaming `n > 1` is supported for routes with `chat_multiple_choices=true`;
provider SSE chunks are passed through without buffering, including chunks with
multiple `choices`, interleaved choice indexes, and the final empty-choices
usage chunk.

Client disconnect handling is best-effort through generator cancellation cleanup. The code records a provider failure for detected cancellation, releases the quota reservation, and releases rate-limit concurrency when Redis rate limits are enabled. A real ASGI server test closes a stream early and verifies this cleanup path.

Successful text and local function/tool-call streaming are covered by mocked
official OpenAI Python client E2E tests. The missing-final-usage error path is
covered by unit and PostgreSQL integration tests; an additional official-client
assertion for the exact exception shape can be added later if needed.

## Error Compatibility

Errors from `/v1` routes are OpenAI-shaped:

```json
{
  "error": {
    "message": "...",
    "type": "invalid_request_error",
    "param": null,
    "code": "..."
  }
}
```

Provider errors are normalized to safe OpenAI-shaped client errors. Raw provider response bodies are not returned to clients and are not stored. When available, bounded sanitized provider diagnostics are stored for operators in failure ledger metadata.

Lazy (wait) throttling, when explicitly enabled on an individual key for Chat
Completions and Responses, adds two OpenAI-shaped 429 `rate_limit_error` codes
at the Redis rate-limit seam: `lazy_throttling_deadline_exceeded` (the key's
configured maximum wait — the admission budget for all pre-admission wait
steps — was reached without admission; the separately bounded final ID
cleanup afterward grants no extra eligibility) and
`lazy_throttling_waiting_capacity_full` (the per-key or deployment-wide
waiting cap is already reached). Existing `request_rate_limit_exceeded`,
`token_rate_limit_exceeded`, and `concurrency_rate_limit_exceeded` codes and
the Redis-unavailable 503 behavior are unchanged. If the key's effective
policy or route changes while a request is waiting, the request is refused
with 409 `policy_changed_while_waiting` instead of forwarding under the stale
policy. A client that disconnects while waiting is canceled internally: 499
`client_disconnected` is an internal classification (no response is sent to
the closed peer), not a public cancel protocol, and no automatic replay
occurs. No `Retry-After` header is sent by the gateway.

Unsupported endpoints and unsupported provider adapter endpoints are explicit errors; they are not silently proxied.

The versioned authority contract records tool aliases, stores canonical
reviewed policy on keys/templates/routes, and exposes audited operator controls.
It classifies client-operated tools separately
from provider web/file search, code interpreter, hosted shell, image generation,
computer use, tool search, skills, remote MCP/connectors, provider URL fetch,
and `unknown_external_authority`. This taxonomy alone is not an OpenAI
compatibility claim. Runtime consumes it only for the exact bounded OpenAI
Responses `provider_web_search` key/route intersection; all other external
authority remains denied.

`strict_bounded` is the default mode. `external_tool_fenced` is implemented
only for that selected web-search contract and requires exact key/route/operator
intersection plus the documented
exclusive-fence, single-request-overrun, following-block, and unresolved-cost
hold obligations. Client-provided MCP URLs/connector IDs/authorization are never
approved destinations, and local/client tools do not imply provider authority.

## Bounded Generic Backend Seam

The gateway has a generic runtime foundation for an operator-defined provider
config with `kind=openai_compatible`, such as a LAN vLLM endpoint. The config
stores only a server-side environment-variable name for the backend secret;
the factory reads that secret server-side and never accepts it from a client.
The base URL must be an exact `http(s)://host[:port]/v1` URL. HTTP LAN use
requires an explicit confirmation and non-empty audit reason because bearer
credentials and request content traverse that network unencrypted; firewall
and reverse-proxy ownership remains an operator responsibility.

This is implemented runtime plumbing, not a qualification or compatibility claim for any
specific Qwen, vLLM, or other model. The explicit bounded discovery/setup
wizard may preview `/v1/models` and create conservative route/pricing metadata,
but it never performs automatic mutation, health checks, load balancing,
provider-specific translation, or live model qualification. Repository evidence
classifies this seam as `mocked_conformance`; every named live target requires
its own bounded qualification.

## What Is Not Implemented

- Responses cancel/list endpoints,
  Responses hosted tools other than exact bounded OpenAI Responses
  `web_search`, audio
  input/output, image generation, multimodal
  output, background mode, streaming conversation state, streaming
  previous-response state,
  `input_image.file_id`, `input_file.file_id`, `/v1/files`, file
  search/retrieval tools, and MCP/connectors. The implemented text-output
  Responses foundation includes URL/data URL image input, URL/data URL file
  input, non-streaming JSON, typed SSE streaming for stateless requests, and
  non-streaming stored create plus owned retrieve/delete/input-item listing and
  the ownership-checked conversation resource/update/item foundation; see
  `docs/responses-compatibility.md`.
- Other hosted/provider-side tool families for standard keys. Local function
  tools remain allowed as ordinary client-side behavior. Trusted calibration
  keys can use broad discovery policy only for routed Chat Completions requests.
- Files, image-generation, or batch endpoints. The bounded standalone Audio and
  Embeddings endpoint subsets listed in the endpoint table are implemented.
- Native Anthropic API.
- Native provider-protocol adapters beyond OpenAI and OpenRouter. The generic
  OpenAI-compatible and reviewed native-module seams above are constrained
  runtime paths, not a general provider plugin framework.
- Bulk key send-now execution, owner/institution/cohort delete or anonymization workflows,
  usage/audit mutation pages beyond CSV exports, and MFA remain outside the current admin surface.
  Bulk key import preview/execution and owner/institution/cohort create/edit pages are
  admin metadata workflows only.
  Route import preview/execution and pricing import preview/execution are admin
  metadata workflows. FX import preview/execution is also admin metadata:
  preview is no-mutation, execution is confirmed create-only local metadata
  mutation, and neither path calls external FX APIs or providers. They do not
  change `/v1` request/response compatibility.
  Docker/Nginx packaging is deployment documentation and service layout only; it
  does not change `/v1` compatibility. The implemented dashboard and key-email
  delivery workflows are summarized in `docs/compatibility-matrix.md` and
  `docs/security-model.md`.
- Automatic key-email sending by default. Key email delivery is explicit through
  create/rotate email modes, CLI commands, or the one-time-secret-backed email
  delivery detail actions.
- Real upstream smoke tests in the normal test suite.

## Native module foundation boundary

`ProviderConfig.kind=module` is an operator metadata and accounting
foundation, not a new OpenAI-compatible provider claim. Dispatch is restricted
to a reviewed static source registry. The registry contains the bounded
shared configured-completion adapter for facial scoring and ZAP-IT; unknown
module identifiers and missing/invalid profiles still fail closed and
configuration cannot select an import path, class, or plugin.

The `facial-manipulation-scoring` public model is limited to non-streaming
`POST /v1/chat/completions`. Its route must use the exact narrow capability
profile returned by `facial_scoring_chat_completion_capabilities()`: text and
image input are enabled, while streaming, tools, audio, files, multiple
choices, hosted tools, structured outputs, and non-default controls are
disabled. Module routes reserve one request and zero tokens and finalize zero
provider usage tokens plus the fixed request cost.

The adapter accepts exactly one supported non-empty base64 image data URL from
`messages` and translates it to one `image` multipart field at the configured
operator-selected `/v1/score` origin. Text is validation-only and is never
sent, logged, or persisted. The module credential is read only from
`FACIAL_SCORING_API_KEY`; the client gateway credential is never reused. No
live score request or production route activation is implied by this contract.


The `zap-it-1` profile uses the same adapter and non-streaming Chat ingress:
one inline image plus one YAML text part becomes a request to the backend
public `/v1/responses` facade. Assistant content is canonical
`zap-it.public.v1` JSON text plus one annotated PNG in the documented
`message.images` custom-client extension, with zero token usage and fixed-request
accounting. Image output mapping is generic profile data for any service. This does not expose the private multipart `/v1/completions`,
ZIP/debug outputs, client-selected image tools or module Responses ingress.
See [configured completion services](completion-services.md).

## Hard quota exhaustion errors

Exceeding a key's configured cost, token, or total request quota returns HTTP
429 with `error.type = "insufficient_quota"` and the existing stable
`error.code = "quota_limit_exceeded"`. The safe message identifies the limit;
`error.param` is respectively `cost_limit_eur`, `token_limit_total`, or
`request_limit_total`. This also covers a reservation that would exceed the
remaining quota; it does not imply that the used counter already equals the
limit. Accounting, reservations, and enforcement are unchanged.

Temporary per-window request/token limits and concurrent-request limits retain
`rate_limit_error` and their specific codes. Waiting for a rate window does
not replenish a total quota; an operator must extend or reset it. Client
retry and presentation behavior remains client-specific.

### Effective output budget

A supplied positive output-token limit is preserved below the gateway ceiling
and clipped down above it. Defaults are injected only when omitted/null.
Pricing and quota reserve that same effective output budget, plus estimated
input; Chat multiplies output exposure by `n`. This applies to both Chat
aliases, ordinary/gated Codex Responses create and numeric Realtime admission
limits. Compact retains its no-output-field protocol and reserves its own
configured compact default internally. These controls do not alter actual
provider usage finalization or imply a larger backend context.
