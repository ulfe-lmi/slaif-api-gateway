# Security Model

> **Authority:** Current key, credential, privacy, session, logging, and failure boundary
> **Not:** Security certification, penetration-test report, or compliance attestation

This document summarizes the implemented security architecture. It is not a
formal certification, compliance audit, or penetration-test report.

For the locked RC2 target versus the currently implemented scope, see
[`rc2-feature-scope.md`](rc2-feature-scope.md). This document covers security
boundaries for implemented behavior only.

For operational response procedures, see the
[`runbooks`](runbooks/README.md), especially provider key rotation, gateway key
leak response, HMAC secret rotation, one-time-secret encryption key handling,
database restore, reconciliation, Redis outage, PostgreSQL readiness, ambiguous
email delivery, and admin access runbooks.

## Goals

- Reduce damage from gateway bearer key leakage.
- Keep upstream provider keys isolated from clients.
- Enforce hard quota and account for usage before and after provider calls.
- Avoid storing prompts and completions by default.
- Avoid placing plaintext gateway keys in PostgreSQL, audit rows, logs,
  email-delivery metadata, or Celery/Redis payloads.

The Prometheus `/metrics` endpoint is not a public production route. When
enabled, it requires the configured explicit client-IP allowlist; the
production Nginx boundary has no `/metrics` location. The disposable appliance
qualification grants only API-container loopback access so it can inspect the
real exposition and scan it for generated secrets and canaries.

## Gateway Key Lifecycle

The gateway generates OpenAI-looking bearer keys with a configurable prefix,
such as `sk-slaif-`. The `public_key_id` portion is non-secret and supports fast
lookup.

The full plaintext key is shown, written, or delivered only during creation or
rotation. PostgreSQL stores an HMAC-SHA-256 digest of the full key using the
configured server-side HMAC secret version. Key verification recomputes the HMAC
for the stored version and compares it without storing plaintext.

`ACTIVE_HMAC_KEY_VERSION` selects the version used for newly generated keys.
Existing keys continue to require the HMAC secret version stored on the key row.
If a key is lost, rotate it; do not resend an old plaintext key.

## Provider Key Isolation

Provider secrets live in environment variables or deployment secrets. The
`provider_configs` table stores provider metadata and environment variable names,
not secret values. Admin provider config forms accept `api_key_env_var` names
only and reject provider-secret-looking values; they never accept, store, or
display provider key values.
Admin key policy selectors use only local provider-config metadata and local
route metadata. They do not display provider key values, plaintext gateway
keys, token hashes, prompts, completions, or raw request/response bodies.
Versioned client modules are also trust-limited. Module ID/version/fixture
digest are reviewed server-side facts; malformed or mismatched metadata fails
closed. Codex 0.149 identity hints remain transient and untrusted, while its
search declaration candidates cannot select a route, provider, hosted-tool
fence, pricing rule, quota reservation, accounting category, or external
authority. No raw Codex installation, session, thread, turn, workspace, or
request-content metadata is stored, logged, audited, exported, hashed, or
forwarded.
The exact Codex 0.149 Local pair additionally permits the source-derived
visible-reasoning dialect: an absent or null reasoning item ID is preserved as
such, never fabricated, and visible summary/content text is bounded and
transient. `encrypted_content: null` is not encrypted replay; a non-null
encrypted value still requires the existing independently gated ID-bound path.
For function/custom tool continuations in that same pair, an absent item ID
does not weaken ownership: the mandatory call ID must resolve to exactly one
active same-key HMAC reference with matching kind, call and tool identity.
Verified plain tool history is portable across route/provider/model changes;
opaque reasoning/compaction retains those source bindings. Wrong, expired,
duplicate or cross-key references fail closed; a present wrong item ID never downgrades to call-ID-only lookup.
Module version `4` adds only a request-derived name set for exact top-level
zero-argument function declarations. The pair-local stream validator uses it
to accept the provider's empty-string added-to-completed closure without
creating argument events; it grants no tool, route, provider, replay, or
execution authority. Functions with parameters, stale module metadata, other
clients/pairs, and the generic Responses validator remain fail-closed.
Provider catalog proposal tooling follows the same rule: it reads official
provider docs/APIs and writes proposal artifacts to the operator's output
directory only. It does not write raw provider pages/responses to PostgreSQL,
audit rows, cookies, sessions, or logs, and it uses
`OPENAI_ADMIN_DISCOVERY_API_KEY` for optional OpenAI admin discovery instead of
`OPENAI_API_KEY`.

## Local Coding identity and transport boundary

The exact `codex-0.149-responses-v1` -> `local-coding-v1` pair is a static,
non-authorizing selection. Gateway authentication, route/capability policy,
quota, pricing, accounting, and privacy remain authoritative in core
services. The Local adapter receives a separate provider-row service Bearer;
it does not receive or forward the public Gateway Bearer, cookies, caller
headers, or arbitrary internal headers.

Signed mode derives principal, session, and repository values with
domain-separated HMACs from authenticated owner/key truth, a corroborated
transient Codex session namespace, and server-side repository scope. Each
value is an unconditional `h` plus the complete unpadded base64url SHA-256
digest and is checked against the Local peer grammar before signing. The
signature covers the exact method, path, raw query, exact body bytes, derived
fields, timestamp, and nonce. Derivation, signing, and service credentials
are separate roles and are never stored or logged as values. Replay protection
is process-local inclusive-horizon fail-closed
(`process_local_inclusive_horizon_fail_closed`) under the reviewed single-worker
contract: digest-only state retained through the inclusive effective horizon
`max(admission_time + replay_ttl_seconds, signed_timestamp +
clock_skew_seconds)`, strict-later reclamation, no live eviction, fail-closed
capacity behavior (`503 signed_identity_replay_capacity_unavailable`), and
unsafe-clock behavior (`503 signed_identity_clock_unavailable`), with known
replay kept distinct as `409 signed_identity_replayed`. The Gateway validates
the declared signed skew/TTL metadata, but the Local peer configures it
out-of-band; restart and multi-worker guarantees are not claimed. The evidence here is mocked and
cross-contract only, not protected or production qualification.

The Local Coding Responses adapter consumes raw identity-encoded SSE bytes with
a static bounded framer before typed validation. Line, frame, joined-data, and
data-segment ceilings are derived from the reviewed Codex/Local semantic
profile, including worst-case JSON escaping and fixed SSE overhead; a route,
provider, response header, or environment variable cannot raise them. Strict
UTF-8 and complete-object JSON parsing fail closed with safe low-cardinality
codes. The framer exposes only numeric peak-state facts to tests, closes the
upstream stream on overflow/malformed input/cancellation, and never places raw
lines, JSON, reasoning, arguments, identifiers, or credentials in logs,
metrics, audit rows, ledger metadata, OAP evidence, or client errors.

In production, enabled built-in OpenAI/OpenRouter providers require configured,
non-placeholder upstream provider secrets. The server treats `OPENAI_API_KEY` as
a client-facing gateway-key variable, not as the upstream OpenAI provider secret;
likely provider-key values in `OPENAI_API_KEY` fail configuration validation
with a safe message that names `OPENAI_UPSTREAM_API_KEY` but never logs the
value. Production `/readyz` checks enabled DB provider config env-var references
and reports only env var names, never secret values.

Client `Authorization` headers contain gateway-issued keys and are never
forwarded upstream. Provider adapters construct a new upstream `Authorization`
header from the server-side provider secret and use an outbound header allowlist.
Provider-bound JSON request bodies are also reconstructed inside the gateway
from validated, capped, capability-approved fields. The gateway does not forward
the raw client request dictionary upstream or rely on removing a few denied
fields from an otherwise unknown body. The only approved provider-body
construction path is an endpoint-specific normalized upstream request contract
followed by the canonical upstream payload builder.

Responses structured text output follows the same boundary. JSON object mode
and JSON schema `text.format` payloads are text-output constraints, not tools or
hosted authority. JSON schemas are allowed only at the explicit
`text.format.schema` path, require route/model capability metadata, are capped
and counted for input estimation, and must not be stored or logged alongside
Responses input text, output text, raw request bodies, raw response bodies, or
provider event bodies.

Responses input item arrays follow the same boundary. They are accepted as
stateless message input with supported roles and string or `input_text` content
parts. User-message `input_image` URL/data URL parts require explicit
route/model `capabilities.responses.image_input=true` metadata, retain byte
caps, and are counted for conservative admission estimates. Image-count
acceptance defaults to the upstream model (`RESPONSES_MAX_IMAGE_PARTS_PER_REQUEST=0`);
a positive value adds an explicit operator count cap. SLAIF does not fetch image
URLs, decode image pixels, rewrite data URLs, store/log raw image URLs, image
data URLs, or base64 payloads, or treat image bytes as invoice-grade billing
truth. User-message `input_file` HTTPS `file_url` parts and safe `filename`
plus `file_data` data URL parts require explicit
`capabilities.responses.file_input=true` metadata, are capped, and are counted
for conservative admission estimates. SLAIF does not fetch file URLs, parse,
OCR, index, extract text from, store/log file URLs, filenames, data URLs, or
base64 payloads, or treat file bytes as invoice-grade billing truth.
String-only `function_call_output` and `custom_tool_call_output` items are
accepted as ordinary stateless input for local-tool follow-up requests.
Outside the independently gated exact Codex replay documented below,
function-call/custom-tool-call items, reasoning/stateful items, hosted-tool
items, `input_image.file_id`, `input_file.file_id`, and audio content parts are
rejected before provider forwarding. Input item text, image/file payload
material, opaque encrypted reasoning, and string tool outputs are counted for
admission estimates but are not stored or logged.

Responses local function tools follow the same boundary. They require explicit
route/model `capabilities.responses.function_tools=true` metadata and are
canonicalized from bounded `tools[].type=function` definitions. Function
schemas are opaque only inside `tools[].parameters`, are capped and counted as
ordinary input material, and are not stored or logged. SLAIF does not execute
functions, does not add special tool billing, and does not enable hosted tools,
MCP/connectors, web search, file search, code interpreter, computer use, image
generation, tool search, storage, or background mode through this capability.

Responses local custom tools follow the same boundary. They require explicit
route/model `capabilities.responses.custom_tools=true` metadata and are
canonicalized from bounded `tools[].type=custom` definitions with optional text
or grammar format. Custom grammar definitions and string-only
`custom_tool_call_output` items are ordinary input material for admission
estimates and are not stored or logged. SLAIF does not execute custom tools,
inspect or store generated custom-tool input, add special tool billing, or
enable hosted tools, MCP/connectors, web search, file search, code interpreter,
shell/apply-patch/local environments, computer use, image generation, tool
search, storage, or background mode through this capability.

## Chat Completions Capability Policy

SLAIF permissions are endpoint, model, provider, capability/tool,
request-shape, and accounting/data-policy permissions. A model allowlist or
`/v1/chat/completions` endpoint allowlist does not grant local function-tool,
structured-output, logprobs, reasoning-control, hosted-tool, or service-tier
permission by itself.

Current Chat Completions policy allows local/client-side `function` tools,
route-enabled non-streaming local/client-side `custom` tools, legacy
`functions` / `function_call`, `response_format`, JSON mode, and ordinary
streaming. SLAIF does not execute local tools and does not police what a
downstream application does when it receives a local function or custom tool
call.

The Chat Completions field registry is fail-closed. Endpoint and model
authorization do not authorize unknown future request features. Standard keys
and trusted calibration keys reject unknown top-level fields before Redis rate
limiting, route resolution, pricing lookup, PostgreSQL quota reservation,
usage-profile insertion, or provider forwarding. The error includes the field
name as a safe `param`, but not the raw value. Current policy also rejects
custom tools and multiple choices when route metadata does not explicitly
enable them, non-default `service_tier`, audio/image/file/video content,
provider-side lifecycle/state fields, and other unclassified feature-bearing
fields until pricing, accounting, forwarding, and tests exist.

OpenAI upstream evidence for Chat Completions custom tools is tracked in
[`chat-completions-custom-tools-investigation.md`](chat-completions-custom-tools-investigation.md).
SLAIF supports the documented non-streaming request/response shapes only as
local/client-side intent. Custom tool definitions and generated custom-tool
input are ordinary token-bearing Chat Completions material. SLAIF adds no
custom-tool pricing, execution fee, or custom-tool ledger billing columns, and
a later downstream app call with tool results is a separate ordinary gateway
request. Custom tools are not provider-hosted execution authority.

OpenAI and OpenRouter upstream evidence for Chat Completions image/audio/file
surfaces is tracked in
[`chat-completions-multimodal-investigation.md`](chat-completions-multimodal-investigation.md).
Image input, inline file input, and audio input to text output are enabled only
behind explicit route capability flags. Base64 image/audio/file payloads,
external URLs, uploaded file IDs, filenames, audio response bytes, and parsed
file contents can contain personal data or secrets and must not be stored or
logged.
SLAIF may forward bounded image URLs when `chat_image_inputs=true`, but it does
not fetch them. SLAIF does not forward file URLs, file IDs, or audio URLs in
this release. Forwarding any external image URL is provider-side URL fetching,
not hosted web search, but file/audio URL forwarding still needs explicit
privacy and egress policy before support is enabled.

Supported Chat Completions fields are validated against explicit type, range,
count, and byte caps before Redis rate limiting, route resolution, pricing
lookup, PostgreSQL quota reservation, usage-profile insertion, or provider
forwarding. The cap layer keeps local function tools allowed but bounds tool
count, function name and description length, per-tool schema size, and total
schema size. It also bounds custom tool count, name/description, serialized
format, and grammar definition sizes. It also bounds message count/content,
text parts, image part count, remote image URL bytes, base64 image data URL
bytes, inline file part count, file data bytes, filename bytes, allowed file
extensions/MIME types, audio input count, audio data bytes, allowed audio
formats, audio-output format/voice values, `response_format` schemas,
`metadata`, `prediction`, `stream_options`, `stop`, `user`, `n`, and
`logit_bias`. Errors name the field
and policy problem without logging or returning raw messages, prompt content,
image URLs, base64 image/file/audio payloads, filenames, file IDs, file URLs,
generated audio data, transcripts, metadata values, schemas, tool arguments,
provider keys, gateway keys, cookies, sessions, CSRF tokens, encrypted payloads,
or nonces.

Resolved Chat Completions routes are also checked against explicit
`model_routes.capabilities["chat_completions"]` metadata. New seeded or
manually created Chat Completions routes receive conservative capability flags
for the currently supported surface: text chat, streaming, local function tools,
local custom tools, legacy functions, JSON mode, structured outputs, logprobs, reasoning/cached
usage signals, and explicit false flags for hosted tools, multimodal/audio/file
surfaces, non-default service tiers, and multiple choices. Image input is allowed
only with `chat_image_inputs=true`; that flag does not imply hosted tools,
image generation, file input, audio input, audio output, custom tools, function
tools, `n > 1`, non-default service tiers, or Responses support. Inline file
input is allowed only with `chat_file_inputs=true`; that flag does not imply
`/v1/files`, file IDs, file URLs, hosted file search, retrieval, code
interpreter, image input, audio input, audio output, custom tools, function
tools, `n > 1`, non-default service tiers, or Responses support. Audio input is
allowed only with `chat_audio_inputs=true`; that flag does not imply audio
output, top-level audio modalities, `/v1/audio/*`, Realtime, image/file input,
custom tools, function tools, `n > 1`, non-default service tiers, or Responses
support. Non-streaming audio output is allowed only with
`chat_audio_outputs=true` and configured audio-output pricing metadata; that
flag does not imply audio input, `/v1/audio/*`, Realtime, streaming audio
output, custom voices, previous-audio references, hosted tools, custom tools,
function tools, `n > 1`, non-default service tiers, or Responses support.
Standalone Audio API routes are separate again: `/v1/audio/speech`,
`/v1/audio/transcriptions`, and `/v1/audio/translations` require their own key
endpoint permissions plus explicit route/model `audio_endpoints` capability
flags. Chat endpoint permission or Chat audio capability does not imply
standalone audio endpoint permission, and standalone audio does not imply Chat,
Responses, Realtime, `/v1/files`, or provider file-ID lifecycle support.
Standalone embeddings are separate too: `POST /v1/embeddings` requires its own
key endpoint permission plus explicit route/model `embeddings` capability, and
optional `dimensions` require `embeddings_dimensions=true`. Chat, Responses, or
standalone audio permissions/capabilities do not imply embeddings support.
Realtime client-secret issuance is separate again: `POST /v1/realtime/client_secrets`
requires its own key endpoint permission plus explicit route/model
`realtime.audio=true` and `realtime.webrtc_client_secrets=true` capability
flags. Chat, Responses, standalone audio, or embeddings permissions/capabilities
do not imply Realtime support. The gateway returns the provider-issued
ephemeral client secret to the caller for browser/mobile WebRTC use, but it
does not store or log the secret value, instructions text, raw session config,
audio payloads, transcripts, raw SDP, or raw event bodies. OpenAI's current
Realtime docs/SDK describe the secret as reusable until expiry and later
session behavior as client-updatable, so SLAIF does not treat issuance as a
hard actual-usage bound. Quota-limited keys fail closed unless the route also
sets `realtime.client_secret_direct_provider_exposure_accepted=true` and
admission pricing is configured. `/v1/realtime/calls`,
server-side WebSocket proxying, transcription sessions, translation, SIP,
tools, and MCP remain deferred in this first slice.
Multiple choices are only allowed with `chat_multiple_choices=true`;
that flag does not imply hosted tools, custom tools, multimodal support, audio
output, non-default service tiers, or Responses support. Route capability checks
happen after route resolution and before Redis rate limiting, pricing lookup,
PostgreSQL quota reservation, usage-profile insertion, or provider forwarding.
Existing routes without a `chat_completions` block use a documented
compatibility fallback for the previously supported surface; malformed or
unknown Chat Completions capability flags fail closed.

Hosted/provider-side tools are denied by default. Persisted external-tool policy
is consumed only by the exact bounded OpenAI Responses `web_search` contract;
it grants no generic hosted authority. Chat Completions requests with
`web_search_options`,
`web_search`, `web_search_preview`, `file_search`, `code_interpreter`,
`computer` / `computer_use`, `image_generation`, `tool_search`, MCP/connectors,
provider-side `server_url`, `connector_id`, `authorization`, or
`require_approval` markers, unknown tool types, `background=true`,
`external_web_access`, or search-specific models such as `gpt-5-search-api` are
rejected before Redis rate limiting, route resolution, pricing lookup,
PostgreSQL quota reservation, usage-profile insertion, or provider forwarding.
The rejection path returns OpenAI-shaped errors and does not log raw request
bodies, prompts, completions, tool schemas, provider keys, gateway keys,
cookies, sessions, CSRF tokens, encrypted payloads, or nonces.

Objective 017 activates only the provider-contract-qualified OpenAI Responses
`web_search` shape for an explicit `external_tool_fenced` standard key and an
exactly matching route. Its safe evidence is
limited to provider/capability, admitted cap, completed-call count, pricing
source and fee, authoritative status, and a bounded reason code. Queries,
URLs, sources, results, citations, search content, tool arguments/results,
OAuth tokens, provider secrets, and raw response/SSE payloads are never
persisted, logged, returned in errors, or included in safe evidence.

Objective 012 defines the version-1 external-tool policy contract. Objective
013 persists only canonical safe IDs, caps, booleans, mode, and version in
existing key/template/route JSON and adds audited admin/CLI controls.
`strict_bounded` remains the default/current deny-only mode.
`external_tool_fenced` is an explicit standard-key mode only for the bounded
OpenAI Responses web-search contract. Objective 014 implements the fence and
reservation foundation: fence state, reservation pointer, and timestamps live
on the locked `gateway_keys` row; the locked
PostgreSQL key row is the single concurrency authority (Redis is not); fence
expiry never means safe release; and emergency suspend or revoke stops
admission without settling accounting. The fence is bound to the exact
provider name and route UUID of the admitted route; an exact retry must
reproduce every identity fact, and changing provider or route alone is a
fixed conflict. A fence and any committed pending reservation or non-zero
reserved counter can never coexist, in either lock order, and only exact
terminal reservation/ledger evidence with all reserved counters exactly zero
clears the fence; fence acquisition and resolution are audited. Stored
capability declarations reject duplicate IDs before any database mutation.
Active retries require the exact active fence, a pending same-key reservation,
and matching identity facts; held, terminal, missing, cross-key, and conflicting
pointed reservations fail closed. Resolution locks the reservation before the
gateway key and revalidates the fence pointer and evidence after both locks.
The selected web-search runtime consumes this policy after exact key/route
validation. Authentication and ordinary quota admission fail closed against a
committed fence. The accounting hold and reconciliation path is used when the
web-search provider outcome is unknown. Raw URLs,
credentials, labels,
request content, and provider secrets are never stored in this policy.

The taxonomy treats client-operated tools, provider-hosted authority, remote
MCP, connectors, provider URL fetch, and unknown authority separately. Raw
provider names, URLs, credentials, bearer values, cookies, authorization,
prompts, arguments/results, and arbitrary labels never enter the safe decision
DTO. Client-provided `server_url`, `connector_id`, authorization, headers/
cookies, approval, or deferred-loading values never become approved
destinations. A future selected provider contract must resolve opaque reviewed
`remote_mcp:` or `connector:` IDs from server-side configuration, and request
`require_approval` cannot lower the operator/route floor. Unknown, malformed,
mixed, or unreviewed authority is `unknown_external_authority` and denies.

Marker detection is semantic-position aware rather than a recursive keyword
scan. Authority-bearing keys at semantic declaration/control positions still
fail closed, but business fields inside local function parameters/JSON Schema,
descriptions, and custom format/grammar payloads are opaque to this taxonomy
and are never retained in its DTOs. Bounded namespace traversal inspects every child and
denies provider-hosted, raw MCP/connector, unknown, malformed, cyclic,
excessively nested, or excessive-count children. Existing endpoint validators
continue to enforce their own schema, content, depth, size, and secret rules;
this narrower authority answer grants no acceptance, execution, or forwarding
by itself. Only the separately validated OpenAI Responses `web_search` contract
may proceed; every other hosted family remains deny-only.

The implemented web-search fenced promise requires an exclusive per-key fence
while the request is unresolved, accepts that one admitted request can overrun
remaining token or cost quota before control returns, blocks following requests
after exhaustion, and retains a blocking hold for missing, ambiguous,
interrupted, or unreconciled final cost. Provider final usage/cost remains
authoritative when available. This is not provider-invoice truth, zero-overrun
assurance, a compliance claim, or authorization for another hosted family.
Trusted-calibration discovery remains observation, not standard-key
provider/external permission.

Generic backend discovery is likewise an explicit operator preview, not a
readiness probe or automatic refresh. Its response bytes, JSON shape, nesting,
field count, model count, and identifiers are bounded; unsafe identifiers,
redirects, duplicates, and non-JSON/error responses fail closed. Only safe
model IDs are rendered. Execution reloads and re-probes the provider before a
caller-owned PostgreSQL transaction creates route, pricing, and audit rows;
preview state and raw upstream content are never stored. Local-zero and
explicit prices are operator-local metadata, not provider invoice truth.

Standalone embeddings requests follow the same no-storage boundary. The gateway
does not persist embedding input strings, token arrays, embedding vectors, raw
request bodies, raw provider response bodies, provider keys, or client keys.
Only safe aggregate metadata such as endpoint, provider, resolved model,
dimensions, encoding format, aggregate usage, and cost may reach accounting
metadata.

Trusted calibration keys are the narrow exception for discovery. They are real
gateway keys, created through the CLI or admin key creation page only with
explicit confirmation, a short validity window, and a small request limit. They
still use normal authentication, route
resolution, provider-secret isolation, PostgreSQL request reservation and
finalization, usage ledger, usage profiling, and audit behavior. Their
`trusted_calibration_discovery` mode may pass hosted/provider-side Chat
Completions capability markers only when the resolved route metadata
explicitly allows that hosted capability, so a trusted organizer can discover
workflow requirements, but it still denies unsupported endpoints, external
MCP/connectors, provider-side authorization, connector IDs, server URLs,
approval flows, and background/provider-state lifecycle features by default.
Calibration keys are not participant keys.

### Agent Chat Client Profile Boundary (preprotected)

Agent-harness Chat profiles (Hermes Agent 0.22.5, OpenCode 1.19.3) are served
by a shared neutral Chat profile engine with thin statically shipped
bindings; profile identity, tool vocabulary, reasoning-effort values, and
bounds ship as trusted validated DATA under `modules/clients/profiles/`, not
as source tool-name inventories. Selection is made ONLY from the optional
server-authenticated key metadata tuple `metadata_json.chat_client_module`,
which must be exactly `{id, version, fixture_sha256}` with string values. An
absent pin keeps the existing `openai-default` Chat behavior unchanged, and a
present explicit `null` clears only the Chat binding during key
configuration updates. A present pin that is malformed, unknown (including
Responses-only modules), stale, or digest-mismatched fails closed before
Chat admission with `400 invalid_request_error`
(`chat_client_module_metadata_invalid`, `chat_client_module_fixture_mismatch`,
or `unsupported_client_module`); it never degrades to the default dialect
and
never affects the Responses endpoint, whose `responses_policy.client_module`
pin remains Responses-scoped. Headers, User-Agent strings, model names, and
client-request metadata never select or widen a profile. Errors name the
module/field problem safely and carry no raw request, profile, or provider
content.

The initial entries are `hermes-0.22.5-chat-v1` (profile DATA revision 2)
and `opencode-1.19.3-chat-v1` (profile DATA revision 1); canonical fixture
digests are recorded in the "Chat client profile selection" section of
[module-architecture.md](module-architecture.md). Tool names in the profile
vocabulary are client-local function declarations: they grant no hosted,
routing, pricing, or execution authority, consistent with the local-tool
policy above. Client-supplied history is forwarded under the ordinary
client-trust model: per-profile assistant reasoning fields
(`reasoning`, `reasoning_content`) are shape-checked and preserved exactly in
the forwarded body, and no Responses HMAC, item-ID, or cross-request snapshot
mechanism is imported. Same-request tool call/result linkage is positional
and exact (pending, consumed once, all resolved; duplicate, reused, unlinked,
or unresolved linkage fails closed), historical tool names are not
revalidated against the current request's `tools` (client lazy discovery),
and a named-function `tool_choice` must name a current same-request
declaration (the `auto`/`none`/`required` strings are also allowed).
`reasoning_effort` must be a member of the selected profile's effort
vocabulary (Hermes: `minimal`, `low`, `medium`, `high`, `xhigh`, `none`;
OpenCode: `minimal`, `low`, `medium`, `high`, `xhigh`); other values fail
closed with `agent_chat_reasoning_effort_not_allowed`.

Chat profiles pair only with explicit, finite, Chat-capable generic
candidate server pairs; the signed Local Coding server module remains a
Responses-only transport and cannot serve Chat. Both profiles are
preprotected candidates: the protected live-qualification gate is `not_run`,
nothing in the profile DATA grants live qualification, the profiles change
no default request-capture behavior, and this boundary creates no schema,
key-rotation, deployment, or live-qualification claim. Native observations
and limitations are recorded in the agentic-client dossier
([Hermes 0.22.5](agentic-clients/hermes-0.22.5-chat-v1.md)).

## Admin OpenAI Assisted Proposal Boundary

OpenAI-assisted catalog proposal generation is an admin-only operator workflow,
not a gateway user endpoint. It can call OpenAI only when an authenticated admin
explicitly runs the CLI command with the risk acknowledgement or submits the
dashboard proposal form with CSRF and the required acknowledgement checkbox.

The workflow uses the separate `OPENAI_ADMIN_DISCOVERY_API_KEY` environment
variable by default. It does not use `OPENAI_API_KEY`, does not read
`provider_configs` secret values, and never displays or logs the discovery key
value. It asks OpenAI for strict JSON from official OpenAI source URLs, validates
the JSON locally, and renders reviewed TSV proposal content only.

Proposal generation does not mutate `pricing_rules` or `model_routes`; the
existing import preview/confirm/audit pages remain the only mutation gate. Safe
audit/log events may include admin ID, proposal kind, source URLs, proposal
model, row count, warning count, and a diagnostic ID. They must not include raw
model responses, raw webpage text, prompts, completions, cookies, sessions, CSRF
tokens, provider keys, encrypted payloads, nonces, raw request/response bodies,
or generated full TSV content.

The dashboard may submit the final validated TSV from the proposal result page
to the existing pricing or route import preview route. That bridge is
CSRF-protected, preview-only, and subject to the normal import byte limits. It
does not store generated TSV in PostgreSQL, audit rows, cookies, or server-side
admin sessions, and it does not bypass unknown-field, secret-looking-value,
duplicate, conflict, unsupported-row, or update-classification checks.

## Quota And Accounting

PostgreSQL is the hard quota source of truth. Redis rate limiting is operational
throttling only.

Lazy (wait) throttling, when explicitly stored on an individual key, adds a
bounded asynchronous wait at the existing Redis rate-limit seam for Chat
Completions and Responses. Operational waiting state contains only opaque
key/request IDs and timestamps — never request or response content, messages,
tools, authorization headers, or provider credentials. Waiting holds no
PostgreSQL connection or transaction, reserves no quota, and writes no ledger
rows. After a real wait, the gateway re-authenticates the key, re-checks
owner active state, endpoint and request policy, and re-resolves the current
route before any provider work; a key or owner that is revoked, suspended,
expired, deactivated, or otherwise restricted while waiting is refused rather
than forwarded under its former permissions. Disconnected or canceled requests
release their waiting lease and leave no reservation, ledger row, or active
slot behind. The configured maximum wait is the admission budget for all
pre-admission wait steps; once the wait loop ends (admission or deadline),
final opaque-ID bookkeeping is best-effort and separately bounded (5 seconds
per cleanup action), granting no extra admission eligibility or provider
work, with the bounded Redis lease/slot TTLs as the crash backstop. There is
no durable queue, no FIFO promise, and no automatic replay of a canceled or
already-forwarded request.

For supported `/v1/chat/completions` requests, the gateway authenticates the key,
checks policy, estimates input/output/cost, reserves PostgreSQL quota before
forwarding, forwards the request, then finalizes or releases the reservation
after provider response/error handling.

Chat Completions billing is an admission-time budget check plus post-call spend
accounting. For `stream=true`, the per-key Streaming Live-Burn Margin feature
adds a provisional operational brake that can interrupt a Chat Completions
stream when estimated live burn crosses the configured cost or token cutoff.
This is not invoice-grade billing truth and does not replace PostgreSQL hard
quota. If a successful provider response reports actual tokens or cost above
the reservation, SLAIF finalizes the actual usage, marks the reservation
finalized, updates used counters, and records safe overrun metadata in the
usage ledger. That may leave a key above its configured local limits or with
negative remaining balance. Subsequent calls are then blocked by normal
PostgreSQL quota admission checks until limits are raised, usage is reset, or
the key otherwise becomes compliant.

The usage ledger records metadata, token counts, cost, provider/model status,
and safe diagnostics. It does not store prompt text, completion text, uploaded
files, tool payloads, or raw provider bodies by default.

Ordinary quota reservations also snapshot the selected provider, resolved model,
and normalized streaming flag before forwarding. These nullable, low-cardinality
facts let process-crash reconciliation preserve what was known at admission;
they are not proof that transport completed. Pre-migration rows remain
explicitly unknown, and external-tool fence reservations retain their separate
hold semantics.

Current Chat Completions requests also create advisory `usage_profiles` rows
after successful accounting finalization when safe metadata is available. These
rows support future calibration-key and key-template recommendation workflows;
they are not invoice-grade billing truth. They store gateway endpoint path,
provider, requested/resolved model, sanitized provider host/path, token counts,
safe tool counts/function names, provider-reported cost when exposed, and
SLAIF-calculated local cost. Missing provider metrics remain `null`/`unknown`
instead of guessed. Usage profiles do not store prompts, completions, messages,
raw request bodies, raw response bodies, full URLs with query strings/fragments,
credentials, provider keys, plaintext gateway keys, token hashes, encrypted
payloads, nonces, password hashes, session tokens, email bodies, raw
chain-of-thought, tool schemas, tool arguments, or tool results. This is Chat
Completions-only RC2 foundation work; it does not implement Responses API.
For trusted calibration requests, usage-profile metadata may include safe
provenance such as `key_purpose`, `capability_policy_mode`, and observed hosted
capability type names. It still must not include raw tool schemas, arguments,
results, prompts, completions, raw bodies, or secrets.

Admins may summarize trusted calibration-key usage from the CLI or dashboard.
That preview reads safe `usage_profiles` rows only and proposes strict
participant policy values with an explicit multiplier. It is non-mutating: it
does not create participant keys, does not change gateway key policy, and does
not update routes or pricing. After review, admins may create a durable
versioned key template from the proposal with confirmation and an audit reason.
Template creation mutates only `key_templates`, `key_template_revisions`, and
safe audit metadata. It does not create participant keys, mutate existing
gateway keys, or apply policy updates. Hosted capabilities observed during
calibration are stored as review-required rather than silently enabled for
normal participant keys; external MCP/connectors remain denied by default.
Admins may also create one normal standard gateway key from a selected
immutable template revision. That workflow uses normal key creation, records
template provenance on the key, and does not mutate existing keys or template
revisions. Safe Chat Completions streaming live-burn policy snapshots may be
copied from template revisions into created key metadata, but they contain only
enabled state and numeric margins, never streamed content or request payloads.
Bulk participant-key generation remains future work.

Quota, accounting, and reconciliation are covered by invariant-oriented unit
and PostgreSQL tests. The coverage checks that reserved and used counters do not
go negative, repeated release/finalization/reconciliation attempts do not
double-subtract or double-charge, provider-completed usage remains recoverable
after finalization failures, and ledger/audit metadata omits prompt,
completion, raw request/response, key, token-hash, encrypted-payload, nonce,
password-hash, and session-token material. These tests are defense-in-depth and
are not formal verification.

Manual reconciliation exists for expired pending reservations and
provider-completed streaming finalization failures. Provider-completed repair
uses stored safe usage/cost metadata and does not call providers.

Operator procedures are documented in
[`runbooks/stale-reservation-reconciliation.md`](runbooks/stale-reservation-reconciliation.md)
and [`runbooks/provider-completed-reconciliation.md`](runbooks/provider-completed-reconciliation.md).

Celery/Celery Beat can be configured to inspect reconciliation backlog
periodically. Scheduled reconciliation is disabled by default and scheduled
mutation remains opt-in: expired-reservation and provider-completed repair tasks
only execute when the matching auto-execute setting is enabled and dry-run mode
is disabled. Scheduled tasks call the same reconciliation service used by the
CLI, never call providers, and return/log only low-cardinality counts plus safe
IDs and statuses. They do not include plaintext gateway keys, token hashes,
encrypted payloads, nonces, provider keys, prompts, completions, or email bodies
in task payloads/results.

Optional reconciliation alert webhooks are disabled by default and are emitted
only from backlog inspection. Alerting is for operator visibility, not repair:
it does not mutate quota/accounting, does not call providers, and does not send
email. Payloads contain counts by default; when explicitly enabled they may also
include safe reservation or usage-ledger IDs. Webhook URLs may contain bearer
tokens or routing secrets and must be treated as secrets; logs and task results
must not include the full webhook URL.

## Streaming Security And Accounting

Streaming requests force `stream_options.include_usage=true` upstream so final
usage can be captured. Successful streaming requires final provider usage before
the gateway emits a successful `[DONE]`.

For accepted Chat Completions requests, the gateway forwards provider SSE data
chunks without buffering the full stream. This includes plain text deltas,
local/client-side function `tool_calls` deltas, `finish_reason="tool_calls"`,
provider `logprobs` data, and structured-output-compatible chunks when the
request passes the same field registry, capability policy, and cap validation
as non-streaming requests. Streaming `n > 1` preserves provider choice indexes
and final usage chunks without buffering. Streaming does not enable hosted
tools, custom tools, web search, audio output, non-default
`service_tier`, background/provider-state features, MCP/connectors, or unknown
top-level fields.

If final usage is missing, the gateway emits a safe stream error, records the
request as incomplete/failed according to current accounting policy, and does not
emit a normal successful `[DONE]`. If final usage was received but finalization
fails after content reached the client, a durable recovery state is left for
operator reconciliation.

Prompt/completion content, local tool argument fragments, function schemas,
response-format schemas, metadata values, raw request/response bodies, gateway
keys, provider keys, Authorization headers, cookies, CSRF/session tokens, and
encrypted payloads are not stored or logged by streaming diagnostics.

Chat Completions streaming live-burn monitoring is implemented only for
`POST /v1/chat/completions` with `stream=true`. It estimates visible generated
text deltas, including function tool-call name/argument deltas, counts them,
and discards the text. It may store only safe provisional counters and
low-cardinality metadata; it must not store prompt text, completion text,
streamed chunk text, tool arguments or outputs, media payloads, raw request
bodies, provider keys, gateway plaintext keys, Authorization headers, cookies,
CSRF/session tokens, encrypted payloads, or nonces. PostgreSQL remains
authoritative for hard quota/accounting, Redis and in-memory live state remain
temporary operational state only, and provider final usage/cost remains
authoritative when available.

Responses streaming live-burn monitoring is implemented for the supported
stateless text-output `POST /v1/responses` subset and the independently gated
Codex client-tool event slice. It counts visible output text, function
arguments, custom-tool input, and reasoning summary/text; avoids double
counting corresponding done values; discards content after counting; and may
store only safe provisional counters and low-cardinality metadata. It does not
store prompts, completions, streamed chunk text, raw SSE events, tool payloads,
reasoning content, media payloads, raw request/response bodies, or provider
secrets. Background mode, cancel, response listing, Responses audio, and
stateful streaming remain separate work under
[`streaming-live-burn-margin.md`](streaming-live-burn-margin.md).

If token-bearing output was already observed and the stream then ends through
live-burn cutoff, client disconnect, provider/network error, or missing final
usage, SLAIF records only safe estimated interrupted accounting metadata such
as counters, stop reason, and final-provider-usage availability. It must not
store streamed text, raw SSE events, tool payloads, media payloads, or raw
bodies for those interrupted paths.

Admin and CLI Chat live-burn reporting reads only sanitized PostgreSQL usage
ledger metadata. Usage list/detail pages, usage CSV exports, and
`slaif-gateway usage live-burn-summary` may display safe counters, stop
reasons, margins, and final-provider-usage availability. They must not display
raw metadata JSON for the live-burn section, streamed chunks, prompts,
completions, tool arguments, media payloads, raw request/response bodies,
provider keys, gateway plaintext keys, token hashes, Authorization headers,
cookies, CSRF/session tokens, encrypted payloads, nonces, password hashes, or
email bodies. Malformed historical metadata must fail closed into omitted or
`unknown` fields rather than a 500 or raw-value render.

## Chat Completions Non-Message Input Estimation

Chat Completions request policy estimates input tokens before Redis rate
limiting, route resolution, pricing lookup, PostgreSQL quota reservation, or
provider forwarding. The estimate includes message content plus conservative
canonical JSON byte-size upper bounds for serialized non-message object/list
fields that are forwarded to providers, including local function/custom `tools`, `functions`,
object-shaped `tool_choice` / `function_call`, `response_format` JSON schemas,
`prediction`, `metadata`, `logit_bias`, and `stream_options`. Unknown top-level
fields and over-cap fields are rejected before this estimation step and are not
forwarded.

Large tool/function/schema payloads may be rejected before provider calls. The
estimator stores and exposes only safe count metadata such as token estimate,
counted field names, and counted bytes. It does not store prompts, completions,
raw request bodies, raw response bodies, raw tool/schema/custom-tool/grammar payloads, provider
keys, plaintext gateway keys, token hashes, encrypted payloads, nonces,
password hashes, session tokens, or email bodies. Successful requests still
finalize accounting from actual provider usage when available. This is Chat
Completions hardening only; it does not implement Responses API behavior.

## Responses API Security Model

Responses API support is limited to text-output `POST /v1/responses`
with string input or bounded input item arrays, route-enabled user-message
image URL/data URL input, route-enabled user-message file URL/data URL input,
non-streaming JSON, typed SSE streaming, non-streaming local function tools,
non-streaming local custom tools, non-streaming stored-response create, and
non-streaming owned `previous_response_id`.
`POST /v1/responses/input_tokens` is a separate provider-reported count
endpoint for the same local input subset. `POST /v1/responses/compact` is a
bounded non-streaming text-focused compaction endpoint with endpoint-specific
permission, route capability, pricing, quota reservation, and provider usage
finalization. `GET` and
`DELETE /v1/responses/{response_id}` plus
`GET /v1/responses/{response_id}/input_items` are ownership-checked proxy calls
for provider-stored Responses references. `POST`, `GET`, and
`DELETE /v1/conversations` resource calls are ownership-checked control-plane
proxies that store only safe conversation reference metadata, and
non-streaming `POST /v1/responses` may use an owned local conversation
reference when the resolved route advertises conversation capability. It is
default-off and policy-first:

- Responses generation must be explicitly enabled per key through the
  `/v1/responses` endpoint allowlist. Input-token counting must be explicitly
  enabled through `/v1/responses/input_tokens`; `/v1/responses` alone does not
  imply it.
- Endpoint, model, provider, and tool allowlists all apply.
- Route/model metadata must explicitly advertise Responses text/stateless
  capability; Chat Completions capabilities do not imply Responses capability.
- Streaming also requires explicit Responses streaming capability and route
  streaming support. Typed provider events are forwarded without storing
  streamed deltas, and final accounting uses provider usage from the completed
  response event. The completed event, and any upstream `data: [DONE]` marker if
  present, are not emitted as normal success until usage-backed finalization
  succeeds. Missing final usage is not treated as zero cost.
- Local function and custom tools require explicit route capability metadata;
  tool JSON is not blind passthrough and SLAIF does not execute tools.
- Codex `additional_tools` declarations require independent
  `codex_request_envelope` and `codex_client_tools` capabilities on both the
  authenticated key and resolved route. Only the exact pinned `functions` and
  `collaboration` taxonomy is accepted. Recursive provider-authority/hosted
  markers fail closed, schemas and grammar are capped, and SLAIF does not
  execute the declared client-local tools. Only exact child tools in this fully
  gated taxonomy receive the fixed 20,000-byte description qualification cap;
  all descriptions together remain capped at 32,768 bytes. Namespace and
  ordinary function/custom descriptions remain capped at 4,096 bytes.
  The singular schema key `header` is allowed only at the complete pinned
  `functions.request_user_input` UI-label path
  `parameters.properties.questions.items.properties.header`. The detector
  continues recursively below that key and through its siblings. `headers`,
  alternate paths/tools, and all authorization, secret, connector, server,
  approval, MCP, and hosted markers remain denied; ordinary tools receive no
  exception.
- Codex client-tool streaming and replay additionally require
  `codex_streaming_tool_events` on both the key and route. A request-scoped
  validator accepts only bounded declared event/call shapes and exact call-to-
  output linkage. Encrypted reasoning event/replay separately requires
  `codex_encrypted_reasoning_replay` and `codex_request_envelope` on both the
  key and route. Raw calls, arguments, results, reasoning, identifiers, HMAC
  digests, and streamed text remain transient and are never persisted, logged,
  audited, or exported. Only versioned HMAC-SHA-256 digests of replay item/call
  identifiers plus safe ownership/routing/kind/name metadata may be persisted
  after successful usage-backed accounting, with an operator-configurable expiry (default and maximum: 365 days).
- The profile-selected positional-update declaration-history lifecycle
  (shipped preset `codex-0.167.1`, DATA revision `16`) preserves the same
  ownership law: every validated actual function/custom call must yield
  exactly one replay-ownership candidate bound to its original
  `call_id`/positional identity, and any extraction mismatch is a fixed
  safe denial — a validated call can never be silently omitted from
  ownership verification. The facts carry naming only; the gateway still
  resolves every candidate through the existing same-key item/call-ID
  HMAC and exact kind/tool identity checks before any side effect. Verified
  client-tool history is portable; provider/route/model checks remain for
  opaque reasoning/compaction, with ordinary destination policy still enforced. The
  ID-less call form is qualified only for this mode (or the existing
  0.149 path) AND only when the selected profile spec declares
  `allow_idless_tool_call_replay`; an unowned ID-less call is never
  accepted, and frozen legacy profiles keep their existing boundaries.
  When a codec transport refuses a removed/undeclared wire tool on an
  explicit lifecycle request, the rejected output is cleared and only
  the already-parsed usage/cost/provider metadata plus one fixed
  content-free marker remain: the core settles that parsed usage and
  then refuses with a fixed 502 before replay references, storage, or
  return, and no raw or partly decoded provider output crosses
  exceptions, logs, or persistence.
- Fully gated Codex requests also require strict numeric route limits bounded
  by operator ceilings. An omitted output maximum becomes the bounded route
  default (32,768 for the qualification profile), never an unbounded request;
  ordinary Responses retains 1,024. Route/model names and headers cannot grant
  these limits. Gated pinned V1 compact instead keeps `max_output_tokens`
  absent upstream and uses the validated route maximum (128,000 in the
  qualification profile) as its bounded output exposure for context, quota,
  pricing, and safe evidence; ordinary compact is unchanged.
- Image input requires explicit Responses image-input route capability; it does
  not enable `/v1/files`, file IDs, image generation, audio input/output,
  hosted tools, or stateful Responses.
- An explicit operator image-geometry policy may inspect at most 65,536 decoded
  inline header bytes per image for admission estimation. It does not fetch
  URLs, decompress pixels, resize images, rewrite payloads, persist/cache
  headers or dimensions, or grant media capability. Unknown, remote and
  animated sources retain the configured fixed fallback. Raw byte/count
  limits and normal key/route gates remain in force; final usage accounting
  is unchanged. See [media input estimation](media-input-estimation.md).
- File input requires explicit Responses file-input route capability; it does
  not enable `/v1/files`, file IDs, provider-side uploads, file search,
  retrieval tools, Office/spreadsheet formats outside the configured allowlist,
  audio input/output, hosted tools, or stateful Responses. SLAIF does not fetch
  file URLs, parse, OCR, index, extract text from, store, or log file payloads.
- Input-token counting requires explicit
  `capabilities.responses.input_token_count=true`. It does not create a
  Response, does not inject output-token defaults, does not reserve generation
  quota, and does not create a normal generation usage ledger row. Payload
  storage and logging prohibitions are the same as generation requests.
- Compact requires explicit `/v1/responses/compact` endpoint permission,
  endpoint-specific routing/pricing, and
  `capabilities.responses.compact=true`. It is non-streaming and
  text-focused in this slice, rejects storage/background/conversation,
  `previous_response_id`, tools, hosted markers, media/file/audio inputs, file
  IDs, and unknown fields, reserves quota with compact output caps, and
  finalizes from provider usage. Provider compact responses without usage fail
  safely instead of becoming zero-cost successes. SLAIF does not store or log
  compact input, compact output, encrypted compaction content, or raw bodies.
- The independently gated Codex V1 compact slice requires all four prior Codex
  capabilities plus default-off `codex_compaction` on the key and route. It
  verifies every replay item before side effects and permits a different route
  row only through explicit same-provider/same-model compatibility metadata.
  Provider success is accepted only with one exact opaque item, strict usage,
  and a top-level allowlist of required `output`/`usage` plus optional validated
  `id`, `object`, and `created_at`.
  After final usage and PostgreSQL accounting, SLAIF stores only a
  domain-separated HMAC over the opaque compaction ID plus ciphertext with safe
  ownership/routing/expiry metadata. Raw IDs, ciphertext, digests, cache keys,
  history, and bodies never persist or enter logs/audit/metrics/exports/errors.
  Normal compact success metrics and the response occur only after HMAC
  persistence; persistence failure remains charged and produces a safe error
  without either normal success signal.
  V2 triggers, background, hosted tools, MCP, and provider authority remain
  unsupported.
- `/v1/responses` and `/v1/responses/compact` reject non-identity
  `Content-Encoding` before body processing; the gateway adds no transparent
  decompression.
- Stored create requires explicit `capabilities.responses.stored_responses=true`
  and must be non-streaming. SLAIF stores only safe provider response reference
  metadata after successful provider create responses with IDs. Retrieve/delete
  require explicit key endpoint permission and an active local reference owned
  by the authenticated gateway key; missing, non-owned, or locally deleted
  response IDs return OpenAI-shaped 404 and are not proxied upstream.
- Input-item listing requires explicit key endpoint permission,
  `capabilities.responses.list_input_items=true` on the stored route, and an
  active local reference owned by the authenticated gateway key. Only validated
  query parameters are forwarded, returned input-item content is not stored or
  inspected, and missing, non-owned, deleted, or route-incompatible response IDs
  are not proxied upstream.
- `previous_response_id` requires explicit
  `capabilities.responses.previous_response_id=true`, must be non-streaming, and
  is proxied only when the referenced provider response ID is an active local
  reference owned by the same gateway key and compatible with the resolved
  provider route. Unknown, non-owned, deleted, provider-mismatched, or
  route-incompatible IDs return OpenAI-shaped 404 and are not proxied upstream.
- Conversations require explicit conversation endpoint permission for
  resource create/retrieve/delete and
  `capabilities.responses.conversations=true` for non-streaming Responses
  create requests that include `conversation`. SLAIF stores only provider
  conversation reference metadata for ownership/routing. Conversation item
  content is not stored, unknown/non-owned/deleted conversation IDs are not
  proxied upstream, and provider mismatches fail closed.
- Conversation item endpoints require explicit item endpoint permission and an
  active local conversation reference owned by the authenticated gateway key.
  Item create is limited to bounded text message items; list/retrieve/delete
  forward only validated query/path data to the owning provider. SLAIF does not
  store, log, or inspect returned conversation item content, and these resource
  calls do not reserve generation quota or create normal generation ledger
  rows.
- Key-template revisions may carry a sanitized `responses_policy` summary for
  the implemented local/stored subset. Template-created keys copy only that
  safe summary as provenance metadata; they still require normal key endpoint,
  model, provider, route capability, pricing, and quota checks.
- MCP/connectors are excluded.
- `background`, cancel, response listing,
  and compact `previous_response_id` are excluded until ownership mapping,
  quota, accounting, and audit behavior are implemented.
- `store=false` is injected before forwarding when omitted.
- Future hosted/provider-executed tool policies require bounded-overrun cost
  calculations that admins can inspect before enabling the policy.
- Pricing catalog refreshes must be previewed, confirmed, and audited; refreshes
  must never silently replace production pricing rows.
- Provider secrets remain server-side and are never accepted from Responses
  request bodies or dashboard policy forms.
- Plaintext gateway key rules are unchanged.

### Calibration Keys And Usage-Derived Recommendations

Calibration keys are ordinary gateway keys with deliberately lenient limits for
trusted organizers. Admins may analyze their safe usage metadata to recommend
stricter templates for participant keys.

The workflow may use endpoint, provider, model, token-count, tool-count, and
cost metadata. It must not store raw prompts, completions, raw request/response
bodies, raw tool payloads, raw chain-of-thought, plaintext gateway keys,
provider keys, session tokens, password hashes, encrypted payloads, nonces, or
email bodies. Reasoning or thinking token counts are safe operational metadata
when a provider exposes them.

Recommendations are never automatic mutations. An admin must review assumptions
and explicitly confirm any generated template or single-key creation. The
implemented template policy surface covers only safe local/stored Responses
capability summaries; hosted/background/conversation-item/multimodal policy and
bulk key creation from templates remain future work.

The central implementation contract is
[`responses-compatibility.md`](responses-compatibility.md).

## Codex Request And Client-Tool Boundary

The first runtime Codex slice is request-shape permission, not client identity
or tool authority. A request that contains an approved envelope field,
`text.verbosity`, or a message `id` requires both an explicit
`codex_request_envelope` capability in the authenticated key's sanitized
Responses policy and the same explicit capability on the resolved route.
Missing or malformed key policy denies before route/database work. Route denial
happens before Redis, pricing, PostgreSQL quota reservation, or provider work.
Headers, user agents, model names, and endpoint permission never substitute for
either gate.

Approved `include`, `parallel_tool_calls`, `prompt_cache_key`, `reasoning`,
`text.verbosity`, and message `id` fields are bounded, canonicalized, and
reconstructed rather than raw-passed through. The prompt-cache key and message
ID are opaque transient provider inputs: the gateway does not parse them or use
them as identity, ownership, routing, persistence, or state authority. It never
stores, logs, audits, exports, or echoes them.

`client_metadata` has a stricter boundary. Only capped string values under the
pinned Codex 0.147.0 installation/session/thread/window/turn key vocabulary are
accepted. The gateway deliberately does not parse embedded turn-metadata JSON,
which may contain workspace URLs or tool mappings. The entire field is dropped
after validation and never reaches providers, persistence, logs, audits,
accounting, hashes, metrics, exports, or error echoes. Reasoning request values
and encrypted reasoning content likewise must not enter those local surfaces.
Raw replay identifiers and their HMAC digests also must not enter logs, audits,
metrics, ledger metadata, exports, or errors.
Safe admission evidence contains only approved field names and aggregate
byte/token counts.

Pinned `internal_chat_message_metadata_passthrough` has an even narrower
history-only privacy boundary. It is accepted only with every Codex key gate and
only on message, reasoning, function/custom call and output, or compaction
items, as null or a canonical JSON object capped at 32,768 bytes. The gateway
does not inspect nested turn/tool details for authority; it copies the item and
discards the entire field before strict canonical validation and every provider,
metering, replay, HMAC, persistence, logging, audit, metric, export, error, or
evidence surface. The dropped bytes count as zero model input. Partial gates,
ordinary requests, `additional_tools`, hosted/provider items, unknown types, and
all other endpoint shapes remain fail-closed.

Pinned optional IDs on fully gated Codex function/custom output items remain
transient provider/model history. They use the same bounded non-secret ASCII
item-ID validation and request-wide uniqueness check as other Codex history
IDs, and their canonical bytes are metered. They do not grant tool, execution,
route, provider, replay, or HMAC authority; the immediately preceding
HMAC-owned call and exact `call_id` remain mandatory. Raw output IDs never enter
persistence, logs, audits, metrics, exports, errors, or safe evidence. Ordinary
outputs, malformed/duplicate IDs, unknown fields, and broken or cross-type
linkage remain denied.

On the exact `codex-0.149-responses-v1 -> local-coding-v1` pair, assistant
history may contain only exact `output_text` content parts with non-empty valid
Unicode text. Each is validated as bounded ordinary input, counted by the
existing text metering and admission estimate, and remains transient request
content. Other clients, roles, part shapes, and extra fields fail closed;
assistant history text never enters persistence, logs, audits, metrics, exports,
or safe errors.

The separate client-tool declaration slice accepts at most one developer
`additional_tools` item only when `codex_request_envelope` and
`codex_client_tools` are each present on both the key and route. It admits
exactly the pinned `functions` and `collaboration` namespaces and exact nested
tool name/type placement. Unknown, missing, duplicate, moved, nested namespace,
hosted/MCP, connector, server, authorization/header/secret/approval, shell-tool,
patch-tool, computer, web/file-search, code-interpreter, image-generation, and
tool-search shapes are rejected. Function schemas have byte/depth/property
caps; `exec` requires a bounded allowlisted grammar. SLAIF executes no declared
tool, and accepted declarations do not authorize provider-hosted tools.

Declarations, descriptions, schemas, grammar, and `none`/`auto`/`required`
choice are transient provider input and conservatively metered, including the
complete bytes of any pinned 18,137-byte child description admitted under the
20,000-byte Codex-only cap. Declarations, tool arguments/results, and client IDs
never enter persistence, logs, audits, or
exports; safe evidence contains only approved category names and aggregate
byte/token/count data.

Streaming calls and replay additionally require
`codex_streaming_tool_events` on both the key and route. Encrypted reasoning
event/replay independently requires `codex_encrypted_reasoning_replay` and
`codex_request_envelope` on both surfaces. A request-scoped state
machine accepts only bounded created/in-progress, output-item, declared
function/custom delta, reasoning summary/text, output text, and completed event
families with exact IDs, indexes, sequence, cumulative values, names,
namespaces, and call linkage. Provider failure/error terminals and any unknown,
orphan, duplicate, mismatched, oversized, hosted-authority, or undeclared shape
fail closed to a safe gateway event. The successful completed event is held
until final accounting and any required replay-reference persistence.

Visible reasoning is not replay authority. Its optional/null ID and bounded
UTF-8 summary/content are ordinary request material for the exact 0.149
dialect only; OpenAI/default and Codex 0.147 paths retain their existing ID
requirements.

Replay accepts only an exact encrypted reasoning item or an exact declared
function call / `functions.exec` custom call with one immediately adjacent
matching result. Pinned Code Mode custom output may use its bounded exact
`input_text` part list; other content arrays remain denied. Replay is rejected
before Redis, pricing, quota, or provider access unless every referenced item
has an active same-key HMAC row with exact kind/call/tool identity. Plain
client-tool history can move between permitted routes; opaque reasoning and
compaction additionally require provider/route/model compatibility after
selection and before those later side effects. Raw IDs are
domain-separated and HMACed with the existing versioned key material; missing
HMAC key material fails closed. Rows store no encrypted content, summary,
arguments, results, prompts, bodies, or raw/digest identifiers and expire after
the configured lifetime (default and maximum: 365 days). Client replay remains separate from provider-managed
`previous_response_id` and conversation state. All input items are rebuilt and
counted conservatively. The gateway never executes the tool. Key templates
propagate any Codex capability only from an explicit reviewed snapshot, enforce
its prerequisites, and defaults/trusted calibration discovery add none.

## Codex Qualification, Profile, And Pilot-Key Boundary

`capabilities.codex_qualification` is parsed as an exact fixed object. It does
not grant authority by itself and is never inferred from a model name, header,
provider, or single capability flag. Qualification also validates the complete
reciprocal route pair, route gates/limits, provider state, active endpoint
pricing/accounting, FX, and that both rows win normal provider-constrained
runtime ranking. Missing declarations are reported as
`not_declared`; any malformed, extra, partial, disabled, mismatched, or stale
state fails closed with enumerated low-cardinality reason codes. Safe CLI/admin
results contain only state, fixed pinned identifiers, route UUIDs, and those
reason codes. They exclude provider secrets, gateway keys, arbitrary notes,
unsafe URLs, raw pricing metadata, prompts, and content. Admin route detail
retains the pre-existing raw capabilities view for authenticated operator audit
without adding raw pricing bodies or a qualification mutation shortcut.
Positive qualification calls the same strict runtime capability parser used by
ordinary and compact requests. It requires baseline `responses.text=true`,
known boolean nested flags, and the exact stateless/streaming/compact and five-
gate operation contract; unknown or non-boolean nested values fail closed with
only a fixed reason code.

The profile renderer accepts only a validated credential-free gateway base URL
and returns two logical TOML artifacts: a provider fragment for
`$CODEX_HOME/config.toml` and a complete named profile-v2 file for
`$CODEX_HOME/slaif.config.toml`. It never accepts or reads a key, expands the
home path, writes config, selects project-local auth, or emits
`model_catalog_json`. The user supplies the gateway key only through the
standard `OPENAI_API_KEY` child environment and invokes
`codex --profile slaif`.

The admin Codex protocol-pilot checkbox remains within ordinary key creation,
CSRF, KeyService, and audit paths. Before any key mutation, the server requires
explicit confirmation, a standard key, exactly one selected ready provider and
`gpt-5.6-sol`, the exact three endpoints, no allow-all switches, positive finite
request/token/EUR cost limits, and an audit reason, then performs a fresh route/
pricing readiness check. It writes only the five canonical Codex key gates and
local `function`/`custom` tool types. Trusted calibration, hosted tools, MCP,
background execution, provider-managed state, and gateway tool execution are
not enabled. Direct creation results receive an allowlisted summary containing
only those fixed names. The email-delivery result preserves plaintext
suppression, and no raw JSON or arbitrary policy metadata is rendered.

The route declaration remains only `protocol_qualified`. The isolated exact-0.147.0
profile verifier uses private temporary 0700 directories, 0600 credential-free
files, a child-only fixed dummy key, dead external proxies, and a numeric
loopback listener. Raw request/subprocess data is held only for bounded in-memory
validation and discarded; output is fixed booleans/counts/version. It makes no
real provider call. The verifier accepts no arguments, owns its ephemeral
loopback URL, rejects extras without reflecting them, and therefore cannot
misrepresent an unused operator-supplied endpoint. It does not establish
production or provider-E2E readiness.

Objective 011 adds a separate manual local gateway phase gate. It requires a
canonical disposable `postgresql+asyncpg` URL on numeric loopback with an
explicit TCP port and rejects query/fragment/control/whitespace and connection-
override ambiguity. It refuses ambient `DATABASE_URL` and real-provider
variables, generates ordinary keys through `KeyService`, and runs five exact-
Codex children through the real app, private no-persistence Redis, and a
scripted numeric-loopback upstream. One shared helper creates and verifies each
`0700` root/home/workspace and both `0600` credential-free profile files before
the child starts; cleanup resolves the platform temp directory and rejects any
target outside its unique generated root. External proxies fail closed,
retries are disabled, and only the tool scenario uses workspace-write. The
mock proves the gateway replaced client auth with its dummy server key and
removed client/admin/internal headers. Successful local exec requires the exact
linked per-run output sentinel after a zero-exit `pwd`; final text requires the
exact structured agent marker. Exact Decimal component/native/EUR money and
zero reserved money are reconciled for every successful key/ledger, while
interruption/provider-error rows require their distinct safe error contracts
and zero actual costs. Raw HTTP/SSE, subprocess output, prompts, completion,
tool payloads, failure bodies, and opaque reasoning/compaction material remain
bounded in memory and are discarded. Database proof scans known text/JSON
columns for every per-run exec/final/failure sentinel and requires replay rows
to contain only HMACs plus safe ownership/routing/expiry metadata.

That gate establishes local gateway qualification and prepares—but does not
execute—the separately authorized bounded OpenAI runbook. It does not make
production, full-compatibility, or real-provider claims;
`real_provider_e2e=false` remains authoritative.

## Codex Protocol Capture Evidence

The versioned Codex evidence process is documented in
[`codex-compatibility.md`](codex-compatibility.md). Its live actions use a
private temporary Codex home, an empty work directory, a fixed dummy API-key
canary, and one numeric `127.0.0.1` ephemeral listener. They remove inherited
provider/auth variables and do not read the operator's Codex config, auth
store, history, plugins, memories, rules, project `AGENTS.md`, or user prompts.

Raw request headers/body and Codex subprocess output exist only in memory for
bounded parsing and are discarded. They are never written to the fixture,
logs, exceptions, stdout, or stderr. The checked-in fixture keeps only
allowlisted structural field/type/discriminator data, redacted authorization
presence, header names/classifications, safe tool/schema shape, selected
non-free-text bundled-model metadata, fixed mock event shapes, and safe
compatibility reason codes. It excludes authorization values, prompts,
instructions, client identifiers, description values, arbitrary schema
property names/values, grammar-definition values, raw bodies, and provider
traffic. Capture status `not_compatible` is evidence of fail-closed behavior,
not authority to relax tool, privacy, routing, quota, or accounting controls.

The separate reasoning-replay manual verifier uses the same isolation boundary
and accepts exactly three loopback requests. Its fixed in-memory streams cause
two harmless `functions.exec` calls whose Code Mode sources are only
`text("SAFE_REPLAY_ONE")` and `text("SAFE_REPLAY_TWO")`; the second stream also
contains one synthetic opaque encrypted reasoning item. The third request must
replay that reasoning item and both exactly linked call/output pairs before the
verifier returns a fixed final assistant event. It prints only fixed safe
booleans, counts, and types; raw IDs, encrypted content, summaries, arguments,
results, prompts, headers/bodies, subprocess output, and assistant text are
neither written nor printed. Pytest exercises only pure harness validators; CI,
startup, Docker, migrations, and HPC verification never invoke the installed
Codex binary.

## OpenCode Responses Client Profile And Id-Less Reasoning Replay Boundary

The pinned native OpenCode Responses module
`opencode-1.19.3-responses-v1` is selected only from the authenticated
server-side key metadata tuple
`metadata_json.responses_policy.client_module` (`{id, version,
fixture_sha256}`). An absent or `null` pin leaves the default Responses
module unchanged. A present malformed, unknown, stale, or
digest-mismatched pin fails closed before admission
(`client_module_metadata_invalid`, `unsupported_client_module`, or
`client_module_fixture_mismatch`; a present-but-`null` digest is a fixture
mismatch), and a key/route pair outside the two reviewed server pairs,
`openai` and `openai-compatible`, is denied
`400 incompatible_client_server_pair` before forwarding. Headers, model
names, and request metadata never select a module.

The pinned SDK replays encrypted reasoning items without item IDs or
statuses. A policy flag alone was therefore unsafe: the prior reasoning
replay HMAC bound the item ID only, and the extraction path silently
omitted ID-less encrypted reasoning, so allowing ID-less ciphertext would
have admitted references that no keyed digest authenticated. The module
instead uses an owned ciphertext-derived reference path: a domain-separated
v3 digest (`slaif-codex-replay:v3:reasoning:{len}:{ciphertext}`) over the
bounded ciphertext (non-empty, at most 1,048,576 bytes), held in immediate
memory only and stored as an HMAC-only reference after successful finalized
output. The flag `allow_idless_encrypted_reasoning` remains default `False`
in every other policy spec and is AND-ed with
`codex_encrypted_reasoning_event_requested` in the streaming profile
policy. No fabricated protocol ID is introduced, no raw reasoning content
is persisted or exposed, and no schema change is made. References are
bound to the same key and the same route/provider/model; duplicate
identical ciphers in one request, missing, empty, or oversized ciphertext,
id-present reasoning carrying a ciphertext, altered, foreign, or stale
references, and route/provider/model mismatch are all denied. Present
invalid IDs and any issued-ID/ciphertext association keep their existing
denials, and the legacy Codex and default presets, including the legacy
digest bytes, are unchanged. The visible reasoning lifecycle is distinct
and carries no opaque authority: the observed absent, null, and empty
cipher states are accepted as bounded visible output on the selected
profile (absent and null dropped by the pinned SDK, empty string kept
verbatim), issue no v3 alias, and grant no opaque HMAC reference — only
the non-empty bounded ciphertext follows the HMAC reference path above.
All six 228-c loopback cases, including the three visible variants,
passed through the actual task Gateway and real PostgreSQL against the
separate loopback mock upstream, as recorded in the consolidated
verification record.

The gateway strict zero-retry forwarding rule is a gateway policy, not a
native client guarantee. The pinned OpenCode session hardcodes a bounded
native retry policy (`RETRY_MAX_RETRIES=5`, no override parameter) above
the SDK default of zero retries, so zero native HTTP retries are never
claimed for this profile. The 227-c human-authorized bounded LAN Chat
qualification is executed historical evidence whose documented stock-retry
exception applied to that execution only. The standing, separately
approved bounded 228 LAN plan for this Responses module (human-approved;
execution gated on the root CI/setup review of the frozen candidate, not a
new human decision) explicitly allows stock native retries as a plan term.
The module is a preprotected candidate with the mock half of its
preprotected obligations completed (six pinned OpenCode 1.19.3 loopback
cases through the actual task Gateway and real PostgreSQL); the LAN half
and the protected live-qualification gate remain `not_run`, and nothing in
this boundary grants live qualification or production certification.

## Catalog Refresh Research Boundary

The opt-in catalog-refresh research fallback (`collect --research`) runs a
real Codex CLI outside the repository, in a private per-task workspace,
inside ONE enforced outer boundary (Docker). The boundary covers the CLI and
every tool/child it spawns; there is never an unsandboxed host fallback, and
an unavailable boundary refuses research (safe code, deterministic
dispositions stand).

Enforced limits (verified from the daemon and the container, not just the
command line):

- **Process/filesystem:** nonroot (the researcher runs as the invoking
  uid, which must already be nonroot; when the invoking process is root it
  is dropped to the fixed unprivileged fallback uid 65534), read-only root
  filesystem, all capabilities dropped, `no-new-privileges`, bounded
  PID/memory/CPU, and
  task-only mounts: the verified pinned CLI binary, the captured official
  evidence bytes, the checked-in instruction template (copied as the
  task-local `AGENTS.md`), the checked-in output schema, the task JSON, and
  empty task-local config/home/output scratch. No host repository, home,
  `.codex`, `.env`, SSH/Git credentials, FIFOs, Docker socket, database, or
  shared volume is reachable; host canary files are probe-verified absent
  before any model work.
- **Network:** the researcher joins only a task-internal bridge network
  created `--internal` with the standard isolated gateway mode (IPv6
  disabled); an owned probe container on that network proves, before any
  model work, that the task relay is reachable while the host canary
  listener, the external internet, the upstream host, and (forward mode) the
  configured upstream endpoint itself are all unreachable.
- **Credential isolation:** the researcher holds only a synthetic task
  credential for the task-owned relay. In forward mode the operator
  credential lives in a private 0400 file inside the relay's read-only
  mount — never in argv, env, or logs, and never mounted into the
  researcher. No database, provider, or seal secret exists in the task
  environment.
- **Model authority:** the relay is inference-only for the configured
  model/path/credential and refuses background/state/store references,
  provider-hosted tools, MCP/connectors, unknown or unreviewed tool
  authorities, oversized requests, and redirects BEFORE serving or
  forwarding. The CLI is further narrowed at qualification to the reviewed
  local (client-executed) tool catalog, with hosted web search, delegation,
  goals, and the image tool disabled; the researcher's local tools execute
  only inside the enforced boundary.
- **Worker-only sandbox override:** on hosts where the kernel/AppArmor
  denies unprivileged user namespaces (so the CLI's nested bubblewrap cannot
  start), the CLI runs with a sandbox override INSIDE the independently
  qualified outer container. The override is never used on the host and
  adds no authority beyond the enforced outer limits; it is documented as
  a worker-only choice, not a relaxation.
- **Bounds and honesty:** finite task/elapsed/output bounds (no silent
  truncation), a measured identity set by the parent (actual CLI version
  and binary hash, template/output-schema identity, safe counts, elapsed
  time, safe failure code, result hash), and cleanup of ONLY the
  label-verified owned resources (a failed cleanup is observable and
  refuses would-be success).
- **Result handling:** the only result is the CLI's final message, schema-
  validated (bounded JSON with per-cell locator + exact raw quote), written
  to one expected path and captured with the anchored no-follow bounded
  reader. The parent re-resolves every locator/quote against the captured
  bytes before any fact enters the bundle; every sealed fact is re-grounded
  again at review/verify time. Raw reasoning, session transcripts, and
  model debug output are never stored.

## Operator Request Capture Privacy Boundary

The operator request-capture facility is a default-OFF, finite, local
diagnostic store. It is the only path in the gateway that persists incoming
request content, and it is bounded as follows:

- **Explicit consent and finite scope.** Full incoming-request capture is
  human-authorized only for a finite, operator-armed window: an exact
  endpoint path, optional verified-key UUID filter, a finite request count,
  and an absolute TTL. Reading configuration never creates a window;
  exhaustion and expiry never re-arm, even across restarts.
- **Masking of authentication material.** Every stored path/query/header/
  body byte is masked for the known incoming authentication values: the
  gateway Bearer token (replaced by its public hint), `Cookie` secret values,
  `Proxy-Authorization` decoded credentials, and explicit credential
  query/body fields — in raw, percent-encoded, and JSON-escaped copies.
  Ordinary prompt text is never masked except where it equals a known
  secret value.
- **Incomplete capture stores nothing.** If the body was truncated by the
  budget, the client disconnected, the application never consumed the body,
  or buffering failed, **zero body bytes are persisted**; the record stores
  the precise reason and byte counts. This prevents a truncated prefix that
  could carry a near-complete credential (raw, percent-encoded, or
  JSON-escaped) from being written to disk.
- **Local-only, permissioned storage.** Artifacts live only in the
  operator-owned `0700` capture directory with `0600` files, bounded
  non-blocking locking, no-follow regular-file checks, atomic publication,
  and only-recognized-name cleanup. There is no database schema, no admin
  UI surface, and no remote export; captured content is never written to the
  structured logs or metrics. The file permissions are the access boundary
  (the owning OS user and root can read the files directly), and the
  size-capped `slaif-gateway request-capture inspect --request-id` CLI
  command is the bounded operator convenience path.
- **Zero impact on the request.** The observer is a pure ASGI tee: the
  application is called exactly once, forwarded request bytes are unchanged,
  and every capture failure degrades to a safe skip. Authentication,
  validation, admission, accounting, and provider forwarding are unaffected.
- **Reverse-proxy caveat.** The gateway can capture only what reaches it:
  bytes rejected upstream by the reverse proxy (for example Nginx's
  API `client_max_body_size 128m` limit) are not visible to the gateway, and
  reverse-proxy/server access logs may independently record credential
  querystrings. The runbook requires safe-formatting or disabling access
  logs during capture; the gateway does not claim control over arbitrary
  external operator logs.
  The API transport allowance is independent of the default 10 MiB capture
  body budget; capturing larger bodies requires explicit operator budgets,
  and capture limits never change normal request acceptance.
- **Trust model.** The facility assumes a trusted, operator-owned local
  directory. It is not a hostile same-UID filesystem jail: symlink/FIFO/
  ownership checks protect against accidents and path confusion, not against
  a same-UID attacker.

Operator procedure: [runbooks/incoming-request-capture.md](runbooks/incoming-request-capture.md).

## Content-Free Request-Failure Diagnostics Boundary

The request-failure diagnostics facility is a default-OFF, bounded,
content-free operational index over ONE small PostgreSQL table. It is NOT a
request-content exception (that remains exclusively operator request
capture) and is bounded as follows:

- **Content-free by construction.** Records store only the public error
  code/param, bounded classifier reason, actual observed numeric decision
  facts, endpoint template, actual observed wire status/stream outcome,
  deployment revision, and (where authentication succeeded) the gateway key
  UUID. Route identity is the configured pattern/UUID — never a raw model
  wildcard suffix or URL/path/query value. No request or response bodies,
  prompts, tool arguments or results, media URLs, headers, queries, or
  credentials are ever stored, and the serialized record is hard-bounded to
  8 KiB with a finite known fact-field vocabulary: unknown fact FIELDS are
  rejected at the typed service boundary and drop the write (never
  guessed), while unsafe optional code/reason/param path VALUES are
  projected to unavailable with the remaining failure facts preserved.
- **Known-secret protection at the client-ID boundary.** Client request
  IDs are untrusted: a complete incoming authentication secret can appear
  as an ID or metadata value. The stored `client_request_id` is masked with
  the same pure known-secret discovery/masking used elsewhere (gateway
  Bearer, cookie secrets, `Proxy-Authorization`, explicit credential
  fields, custom gateway prefixes); when discovery is incomplete or faults,
  the value is omitted with a fixed safe reason rather than stored. This is
  known-shape protection, not universal content sanitization.
- **Log-binding alias masking.** The request-ID structured-log binding is
  alias-masked/omitted at the log boundary (`api/middleware.py`; the
  existing redaction pipeline in `logging.py` is unchanged). The wire
  `X-Request-ID` echo, the `X-SLAIF-Diagnostic-ID` correlation header, and
  all authentication decisions are unchanged; any masking fault omits the
  log binding without failing the request.
- **Lookup IDs grant no authority.** `diagnostics request show` resolves
  retained records for operator inspection only; a lookup ID never
  establishes authentication authority, and no record editing, raw SQL,
  secret recovery, or audit-log retention changes exist in the surface.
- **Response decisions unchanged.** One bounded, best-effort write at the
  terminal outcome in an independent transaction (never the accounting
  transaction), under the configured write timeout; the awaited write may
  add bounded completion latency, and every write failure drops the record
  without changing the response, admission, accounting, holds/fences, or
  cancellation. The operator-request-capture facility remains
  independently default OFF and is neither replaced nor armed by this
  facility.
- **Admin GUI consumer (211-a).** The admin dashboard's Operations ->
  Request diagnostics pages are a content-free, read-only consumer of the
  same retained table: they render only these same safe projections, and
  the ID lookup is a bounded authenticated POST so arbitrary typed input
  never enters a URL, access log, or redirect. Its explicit expired
  cleanup deletes at most 1,000 expired records per run in one
  transaction with one actor/reason/count audit (a pre-commit failure,
  including a late audit write, rolls the run back; a lost commit
  acknowledgement leaves the outcome unconfirmed for the operator to
  check in the audit log and retention status). The admin UI has no
  request-capture control: capture remains the operator-local CLI
  facility above, unchanged.

Configuration: [configuration.md](configuration.md) (Request Failure
Diagnostics, default OFF). Verification:
[verification/2026-10-29-cli-request-diagnostics.md](verification/2026-10-29-cli-request-diagnostics.md).

## Redis Rate Limiting

When enabled, Redis enforces request, estimated-token, and active-concurrency
limits. Active concurrency uses request-specific slots with heartbeat refresh
for long streams and TTL cleanup for crash recovery.

`RATE_LIMIT_FAIL_CLOSED` controls Redis failure behavior. When unset, production
fails closed and development/test fails open. Redis remains fast operational
state; it is not the hard quota source of truth.

Redis outage handling is documented in
[`runbooks/redis-outage.md`](runbooks/redis-outage.md).

## Email And Celery

Asynchronous key delivery uses encrypted `one_time_secrets` rows. Celery task
payloads contain IDs only, such as `one_time_secret_id` and `email_delivery_id`.
They never contain plaintext gateway keys.

Plaintext keys may appear transiently inside the email delivery process because
email is the intended one-time delivery channel. They are not stored in
`email_deliveries`, audit rows, logs, PostgreSQL key rows, or Celery/Redis
payloads. Send-now and enqueue CLI modes suppress plaintext key output because
email/Celery is the selected secret delivery channel.

Email delivery is not mathematically exactly-once because SMTP acceptance and
database finalization are separate systems. The gateway fails closed around that
boundary: before SMTP it persists a `sending` state — for attempts prepared by this
code, the same commit also records the exact destination prepared for that
attempt (the current owner email) as inspection metadata; untouched older rows
may retain creation-time metadata, and actual historical destinations are never
reconstructed or backfilled — SMTP failure before acceptance records a
retryable `failed` status with the one-time secret still pending, and SMTP
success finalizes by consuming the one-time secret and marking the delivery
`sent`. If SMTP may have accepted the message but database
finalization fails, the row is left or marked `ambiguous`; automatic retry is
blocked and operators should rotate the key if receipt cannot be confirmed.

Ambiguous email delivery handling is documented in
[`runbooks/ambiguous-email-delivery.md`](runbooks/ambiguous-email-delivery.md).

CLI email inspection (`email list` / `email show`) is bounded metadata
access: strictly read-only (no decryption, rendering, sending,
consumption, mutation, enqueue, or network), exact-identity filters only,
allowlisted output fields, and fixed safe not-found/unavailable/invalid
outcomes. The last-recorded failure projection reuses existing audit rows
(exact entity, finite known error codes, unknown values reported as
`unavailable`) without exposing raw error prose. Enqueue mode adds one
bounded operator intent audit (safe selected IDs, actor, bounded reason,
explicit intent; the one-time secret is referenced through the safe field
`one_time_reference_id` because the durable metadata sanitizer drops
secret-bearing key names) committed before dispatch, and the Celery task
payload remains exactly the existing three UUIDs — no reason, body,
secret, boolean, policy, or context crosses the broker.

### Bounded SMTP test and email action audit safety (objective 215)

The admin SMTP test surface is bounded and one-use:

- **Reviewed intent, not browser authority.** Prepare validates ONE
  complete mailbox recipient (strict standard-library parse; list-parser
  reinterpretations, group/trailing syntax, raw CR/LF/NUL and credential
  shapes are refused) plus bounded plain-text subject/body, then signs
  a review token bound to the admin, the admin session, and a 15-minute
  expiry. The reviewed facts are JSON-escaped and budgeted against a
  finite full-envelope cap with a derived base64 cap, so a valid
  maximum-size body is never rejected by the token cap. Apply verifies
  the signed facts; posted recipient/subject/body values confer
  nothing. A known incoming authentication alias in a reviewed value is
  refused immediately after verification, before any render or claim.
- **Durable one-use claim before dispatch.** The claim is committed
  durably (actor-bound audit row; the operation identity is the nonce
  derived UUID entity, never the raw nonce text in sanitized metadata)
  BEFORE the bounded SMTP attempt, under a per-actor 3-attempts/60
  seconds budget that counts attempted and unconfirmed sends. A repeat
  or concurrent submit of the same intent is refused by the durable
  claim (at most one message).
- **Lost-acknowledgement semantics.** If the claim commit's
  acknowledgement is lost, the write may be durable: the outcome is
  reported as UNCONFIRMED (never "was not durable"), no SMTP call is
  made, and the durable claim - if it landed - refuses any repeat of
  the same intent. If the SMTP is accepted and only the RESULT
  recording fails, the acceptance is shown truthfully with a
  record-unconfirmed note; the claim and budget stay consumed and the
  row/secret are never rolled back into a pretend no-message state.
- **Audit redaction at the boundary.** The SMTP test handler withholds
  known incoming authentication aliases from the persisted user agent
  BEFORE persistence (UTF-8-safe, fail closed on decode faults) and the
  global durable metadata sanitizer is unchanged. The review/apply
  pages never render raw provider responses; outcomes are finite
  accepted/unconfirmed/failed/unavailable labels. The reviewed message
  never has a gateway key or other secret attached automatically, and
  the review copy says not to paste credentials.
- **Pending-flow audit notes.** The ordinary pending send-now/enqueue
  actions withhold a PROVIDED audit note matching a known incoming
  opaque-auth alias before any audit/SMTP/broker (missing/blank notes
  remain accepted; the failed-only required rule does not apply). The
  ordinary pending enqueue commits the same bounded
  `email_key_enqueue_requested` intent audit before broker dispatch,
  and the Celery task payload remains exactly the existing three UUIDs.

## Redaction And Logging

Structured logging redacts configured/custom gateway key prefixes, bearer keys,
provider keys, cookies, passwords, CSRF/session tokens, token hashes, encrypted
payloads, nonces, and nested sensitive metadata across common key naming styles.
The request-ID log binding additionally alias-masks known incoming
authentication aliases copied into `X-Request-ID` (known-shape protection at
the log boundary only; the wire echo and authentication decisions are
unchanged; see [Content-Free Request-Failure Diagnostics Boundary](#content-free-request-failure-diagnostics-boundary)).

Metrics and logs must not contain real secrets. `/metrics` and `/readyz` should
be internal or allowlisted in production. Production startup warnings make risky
exposure overrides visible but do not replace network controls.

## CLI Safety

`slaif-gateway secrets generate ...` creates server/runtime secrets one at a
time for HMAC signing, admin sessions, and one-time-secret encryption. Without
`--write`, the generated value is printed once to stdout for operator capture.
With `--write`, the CLI updates only the requested env variable and does not
print the generated value by default. It refuses to modify `.env.example`,
preserves unrelated env lines, does not create backup files, and requires
`--force` before replacing existing non-placeholder values.

Text-mode key create/rotate commands may show the newly generated plaintext key
once for operator workflows. JSON output is secret-safe by default: operators
must explicitly use `--show-plaintext` or `--secret-output-file` when capturing
the one-time secret outside email delivery.

`--secret-output-file` writes to a new file with restrictive `0600`
permissions. Send-now and enqueue email delivery modes reject additional
plaintext destinations by default. Destructive reserved-counter resets require
explicit confirmation.

### Reviewed key-configuration batches (objective 203)

`keys batch plan` is a READ ONLY preview: it locks the exact selected key
rows, renders the canonical before/after/diff through the existing shared
policy law, and exits its caller transaction normally (a no-write
transaction may still COMMIT). It writes zero key/audit/material/usage
state and generates no secrets.

`keys batch apply` commits exactly ONE caller-owned transaction containing
every per-key update through the EXISTING `update_key_configuration` law
(same validation, same per-key audit). Every check completes before the
first write; a late validation, write, or audit failure propagates so the
transaction rolls back ALL keys and ALL provisional audits. There is no
partial batch state.

The saved plan file is a review artifact, never authority: it grants no
confirmation, no idempotence proof, and no replay right. Apply re-locks the
exact rows, re-resolves cohort membership AFTER the last potentially
blocking selected-key lock, re-derives every target through the shared law
under the locks, and refuses the whole batch (stale) on membership, status,
configuration, or fingerprint drift with zero writes and zero audits. A
`confirm_external_tool_fenced` value recorded in the plan is informational
only and is stripped before validation; only the FRESH apply-time
`--confirm-external-tool-fenced` flag satisfies the shared fenced law
(repeated decisions re-require it through the same law).

Known-shape protection at the new batch boundary (finite recognized
credential shapes, not universal content sanitization): a recognized shape
in the typed input policy, in a selected key's retained canonical
configuration, in the plan artifact pathname, or in the audit reason is
refused with a fixed safe error before shared validation can reflect the
value into an error message and before any write, artifact, or output;
ordinary values and the existing per-key validation/error law are
unchanged. This is not DLP and makes no claim about arbitrary content.

### Partial record edits and process configuration inspection (objective 204)

`owners update` and `cohorts update` are single-record partial edits through
the shared record services (locked row first, merge, then the existing
complete-update normalization/validation/write/audit; no internal commit, so
a late failure rolls back the row and the provisional audit together). At the
new partial boundary, finite recognized credential VALUE shapes
(`redact_text` patterns: bearer, gateway/provider key, credential
assignments) in a PROVIDED value, in the audit reason, or in the FRESH
current metadata of the selected row are refused with fixed no-echo errors
before any write or audit snapshot, so a stored known shape can never be
copied into the new `owner_updated` / `cohort_updated` audit, even by an
unrelated edit or an explicit clear. Ordinary free-form values (words such
as "session", "token", or "secretariat") are NOT classified as credentials;
existing complete-update and admin-form semantics are unchanged.

`config show` reports only a finite reviewed allowlist of numeric/nullable
numeric budget and lifetime settings from the CURRENT CLI process's cached
`Settings` snapshot. It exposes no provider/HMAC/session/admin/SMTP/database
/Redis credential values, no secret file content, no environment dump, and
performs no DB/network/broker/provider access. An invalid Settings
environment maps to the fixed safe `configuration_unavailable` error with a
nonzero exit; the invalid value and any traceback are never echoed. The
snapshot is qualified in every output as current-process state, not live
API/worker state.

### Reviewed key cloning and review-intent state (objective 208)

The admin GUI clone workflow (G04) adds a browser-session
review-intent state without weakening the existing secret/content
boundary. The review state is an HMAC-SHA256 token over the strict
clone plan document plus the acting admin user ID, admin session ID,
a short expiry, and the one-time delivery mode, keyed with the
existing `ADMIN_SESSION_SECRET`; the token is `b64url(payload).dot.
hex64` and is never echoed in errors, logs, or recovery output.
Apply verifies, before ANY mutation: token format (a digest that is
not exactly 64 lowercase hex characters - including non-ASCII input -
is a fixed controlled refusal before any constant-time comparison),
the HMAC in constant time, the purpose/actor/session binding, the
expiry, and a STRICT re-parse of the embedded plan
(`parse_clone_plan_document`); the plan's source must match the URL
path. Bounded encoded and decoded sizes are enforced at build and at
verify, so the token cannot be used as an unbounded storage channel.
The hidden token is an authority only in the verified form; the
reviewed delivery channel is re-derived from the token, so a mutable
apply field can never turn a reviewed mail operation into plaintext
display or vice versa.

The core execution law is unchanged and reused: locked source
revalidation with fresh fingerprint/policy comparison (stale plans
refused), deduplication on the operation UUID BEFORE creation,
independent key material and identity, zero usage and reservations,
its own replay ownership, and the committed receipt. The generated
key is displayed at most once (none/pending channels) in a private
no-store result page; send-now/enqueue dispatch only after commit,
and a post-commit channel failure renders a recovery state with the
stable target/secret/delivery IDs - never a redisplayed plaintext and
never an instruction to clone again. Re-applying the same valid
operation returns the already-applied target without decrypting or
redisplaying anything.

The outcome recovery view is read-only: it inspects the committed
receipt by source + operation and reports created / not-found /
ambiguous / malformed as fixed safe states (unknown outcomes assume
nothing), with the operation input redacted before redisplay while
ordinary misspelled UUIDs keep their useful fixed error. A
repository-matching receipt missing required identity members is
`key_clone_receipt_malformed`, never a claimed completed clone.
Eligibility and policy-shape refusals (non-standard purpose/mode,
suspended/expired source, fenced source, recognized secret shapes in
the configured policy) are fixed no-echo states; the source policy is
never reset or weakened to force eligibility. No schema, migration,
worker, or runtime-accounting change accompanies this surface.

### Reviewed key-batch and review-intent state (objective 209)

The admin GUI batch workflow (G05) reuses the same browser-session
review-intent pattern for the reviewed key batch: the plan step renders
a `batch_review_intent` token that is an HMAC-SHA256 over the strict
canonical batch plan document plus the acting admin user ID, admin
session ID, a short expiry, and the `batch` purpose, keyed with the
existing `ADMIN_SESSION_SECRET`. The token is purpose-bound (a clone
token is refused by the batch route and vice versa), never echoed in
errors, logs, or the result page (the result page is no-store and
carries no review state), and a bounded encoded size is enforced at
build and verify so the token cannot be used as an unbounded storage
channel. Apply verifies format, HMAC, purpose/actor/session binding,
expiry, and a STRICT re-parse of the embedded plan before any mutation;
the fresh apply-time confirmation is the only accepted source of the
fenced external-tool control (the stored plan is a review artifact,
never authority), and the bounded audit reason is validated with the
same credential-shape law as every other admin action.

One transport boundary is documented because it changed in this
objective: the signed review token is the largest single form field
(up to ~10.67 MiB of base64url for an 8 MiB canonical plan), far above
Starlette's default 1 MiB per-field cap for URLENCODED forms. The batch
apply route therefore parses the form ITSELF with a bounded envelope
headroom (`max_part_size` sized to the token bound plus a fixed margin,
`max_fields` bounded, no files) BEFORE the shared verify/execute path;
a bounded-parse failure is a fixed safe 400 refusal with no size or
field detail redisplayed. No global parser, middleware, storage, or
compression change accompanies this; every other route and the global
Nginx allowances are unchanged (the shipped Nginx templates add a
documented 16 m `client_max_body_size` allowance ONLY for the new
`/admin/key-batch/` locations). The core batch execution law
(objectives 202/203) is unchanged and reused: locked revalidation,
stale refusal on membership/status/configuration drift, per-key
`update_key_configuration` audits inside ONE caller-owned transaction,
and whole-operation rollback on any late failure.

### Admin GUI catalog refresh boundary (G15/217)

The admin "Catalog workspace" is a bounded admin surface over the EXISTING
Core catalog services; it is default-off, feature-local, and performs no
schema migration or key-policy migration.

- **Custody is file state, opened never created**: the operator-owned
  `0700` root and EXISTING `0600` seal key live outside the repository
  source tree and any local PGDATA (configured paths inside those
  locations are refused). The GUI never creates/repairs paths or keys;
  missing/unsafe configuration renders useful setup help with zero
  dispatch, network, or mutation, and cannot take other app routes down.
- **Secret persistence**: the existing pure known-incoming-secret and
  credential-shaped identifier guards run BEFORE bounded form values or
  uploaded bytes reach custody (the raw params of a job record are
  checked, not only later projections); a refusal stores nothing.
  Credential-shaped model tokens are withheld from the model pickers.
- **Uploads**: bounded multipart parsing keeps the strict 8 MiB bundle /
  32 MiB baseline per-file caps with finite envelope headroom; session
  authentication (the established NONROTATING read-auth context) is
  enforced BEFORE any stream parse or file I/O, and fresh CSRF validation
  gates every job/custody/dispatch effect.
- **Mutations are gated**: apply and custody cleanup require the EXISTING
  `superadmin` role (see [Admin Access And
  Lockout](runbooks/admin-access.md)); inspection, collect, review,
  verify, export, and proposal generation remain ordinary-admin actions.
  Apply reuses the session-bound HMAC review intent (bounded TTL, exact
  run/canonical-plan/target/warning-ack binding, current integrity
  rechecks) and the Core one-transaction `apply_reviewed_run`; the GUI
  never re-signs, rewrites, or republishes existing sealed artifacts
  (NEW-ONLY publication with byte/inode identity).
- **Background work**: one closed Celery task family with IDs-only broker
  payloads; job metadata is small local operator-custody state bounded by
  finite active/retained/bytes/time knobs enforced under concurrency
  (full capacity refuses explicitly). The proposal worker path is the
  fixed official-host/path registry over the existing vetted HTTPS
  transport with streamed per-body/aggregate budgets and identity-only
  accept encoding; the assisted seam POSTs only the exact pinned
  `https://api.openai.com/v1/responses` endpoint behind the existing
  deployment-secret + risk-ack gates.
- **Privacy**: artifact downloads and status reads use non-rotating
  authenticated read contexts (no CSRF token churn on polls), bounded
  anchored reads with closed file-name whitelists, and the safe
  projection helpers (no raw params, no inline artifact HTML). The run
  reference reuses the Core run-id grammar (bounded 64 chars) — no extra
  index or mapping. Generated proposal artifacts are UNSEALED (the UI
  makes no cryptographic "verified" claim for them).

## Admin Web Sessions And CSRF

The admin web foundation exposes `/admin/login`, `/admin/logout`, a placeholder
`/admin` dashboard, key list/detail pages under `/admin/keys`, owner,
institution, and cohort list/detail/create/edit pages, provider config pages, model route
pages, pricing pages, and FX list/detail/create/edit pages. The key pages
display safe key metadata only:
prefix, public key ID, hint, owner, status, computed validity state, quotas,
counters, allowed policy summaries, and rate-limit policy. Key detail pages
provide CSRF-protected POST actions to suspend, activate, and permanently revoke
gateway keys through the existing key service and audit behavior.
Owner, institution, and cohort pages display safe record metadata and key count
summaries and provide CSRF-protected create/edit forms for schema-backed record
metadata. These forms require a non-empty audit reason, write safe audit rows
through service-layer logic, reject secret-looking notes/metadata, do not create
keys inline, and do not modify historical usage ledger rows. Delete and
anonymization workflows are intentionally not implemented yet because
owner/institution/cohort records can be linked to historical usage snapshots.
Cohorts are standalone in the current schema; owners can reference institutions
but do not link directly to cohorts. Provider config pages display safe local metadata and provide
CSRF-protected create, edit, enable, and disable forms for provider metadata
only. They may display `api_key_env_var` names, but never provider secret values,
and state changes write safe audit rows through the provider config service.
Model route pages provide CSRF-protected create, edit, enable, and disable forms
for local routing metadata only. Route forms validate exact/prefix/glob match
types, provider config references, priority values, endpoints, and safe metadata;
they may display provider env var names for operator selection, but never
provider secret values. Route state changes write safe audit rows through the
model route service and do not change provider adapter behavior. Pricing pages
provide CSRF-protected create, edit, enable, and disable forms for local pricing
metadata only. Pricing forms parse decimal strings directly, validate
currencies, validity windows, provider references, and safe metadata, and write
safe audit rows through the pricing rule service. Pricing changes may affect
future quota reservation and accounting, but the dashboard does not change the
runtime pricing calculation semantics and does not accept provider secret
values. FX catalog pages provide CSRF-protected create and edit forms for local
FX metadata only. FX forms parse Decimal rates from strings, validate currency
pairs, positive rates, and validity windows, and write safe audit rows through
the FX rate service. FX import preview validates CSV/JSON without mutation, and
confirmed FX import execution re-parses and re-validates server-side, requires
explicit confirmation plus an audit reason, and creates rows only when every row
is a valid supported create. FX changes may affect future EUR conversion, quota
reservation, and accounting, but the dashboard does not change runtime FX lookup
semantics and does not call external FX services. The current FX schema has no
enabled state; active status is controlled by validity windows. Read-only usage, audit, and email delivery pages display
safe activity metadata only. Usage pages do not display prompts, completions, or
raw request/response bodies. Email delivery pages do not display email bodies
because key-delivery email bodies may contain plaintext gateway keys. Audit
metadata is sanitized/redacted before display. These pages do not display
plaintext gateway keys, token hashes, encrypted one-time-secret payloads,
nonces, provider key values, password hashes, admin session tokens, or
prompt/completion content.

Admin passwords are verified with Argon2id password hashes. Successful login
creates a server-side `admin_sessions` row. PostgreSQL stores HMAC-hashed
session and CSRF tokens only; plaintext session tokens are sent only as secure
browser cookies and are not logged or rendered in templates.

### Admin record-choice lookups (read-only, non-mutating)

The dashboard's searchable record pickers call `GET /admin/record-choices`
(allowlisted kinds: owners, institutions, cohorts, providers, model tokens,
endpoint paths, currencies, FX sources, keys, owner emails, one-time
secrets, audit action/target-type/target/actor, request ids, and the
canonical finite vocabularies documented in `docs/admin-usability.md`).
The endpoint is a READ-ONLY lookup boundary:

- It validates the current admin session with `touch=False` — no
  last-activity mutation — and it does NOT refresh the CSRF token, so
  dropdown searches cannot invalidate the already-rendered form's CSRF
  token or otherwise mutate database state (sessions, CSRF hashes,
  domains, accounting).
- An unauthenticated request receives a clean redirect to login; there is
  no anonymous mode.
- It selects minimal columns only: never password hashes, encrypted
  one-time-secret payloads, raw usage bodies, or provider key values.
- Queries are bounded (length-capped search text, `LIMIT`ed result sets,
  distinct/grouped aggregates computed before the limit) and serve the
  latest ~100 eligible records plus server search over older records and
  explicit selected-id hydration.

The one-time plaintext key display on key create/rotation and bulk
import result pages remains a separate, explicit, no-store, confirmed
workflow and is not reachable through the lookup endpoint.

Admin session cookies are `HttpOnly`, `SameSite=Lax` by default, and `Secure`
by default in production. Session validation rejects missing, revoked, expired,
or inactive-admin sessions. Logout revokes the server-side session row and
clears the browser cookie. A password reset (console or CLI) revokes ALL of
the target account's existing server-side sessions in the same transaction as
the new hash and the audit entry; sessions already running a request are not
recalled, and new requests with revoked sessions are refused from the moment
the reset is committed.

Admin login is protected by DB/audit-backed failed-attempt rate limiting. The
gateway counts recent failed `/admin/login` attempts by normalized email and
client IP, records failed attempts and temporary lockout events in `audit_log`,
and blocks password verification while the lockout is active. Failure and
lockout messages are generic, do not reveal whether an account exists, and do
not expose exact attempt counts. Redis is not required for this admin control.
Plaintext passwords are never stored, logged, or written to audit metadata.

Current v1 admin authorization treats all active admin users as full
operators except for three targeted, server-enforced `superadmin`
boundaries: the ENTIRE admin accounts area (every account view and action,
G17/218, gated on every request), the confirm-and-apply step of the
accounting operations area (G14/216), and the catalog workspace's reviewed
catalog-refresh apply and custody cleanup actions (G15/217). These are
narrow targeted exceptions, not a general RBAC model: every other dashboard
/operator action remains available to `role=admin` and `role=superadmin`
alike, and ordinary admins receive a fixed safe refusal only at those
targeted surfaces. There is no automatic elevation and no promote command:
a superadmin is created explicitly, either through the CLI
(`admin create --superadmin`) or through the console's create-account form
with its explicit privileged-role acknowledgement. Inactive admin accounts
cannot log in, and revoked or expired server-side sessions cannot access
admin routes. Operators should treat every active admin account as highly
privileged. Full RBAC and MFA may be added later, but they are not
implemented in the current admin surface.

Login and logout forms use CSRF tokens. Login CSRF tokens are signed and paired
with a temporary cookie. Authenticated form CSRF tokens are HMAC-hashed in the
server-side session row. Admin key, owner, institution, cohort, provider, route,
pricing, FX, usage, audit, and email delivery pages use authenticated GET
routes. Key creation, suspend, activate, revoke, validity-window update, hard
quota limit update, usage-counter reset, rotation, owner/institution/cohort
metadata changes, provider config, route, pricing, and FX metadata mutation forms require a valid authenticated session
plus the per-session CSRF token. The dashboard route import preview form
requires CSRF, validates CSV/JSON/TSV rows, verifies provider references against
provider config rows, rejects unknown fields and secret-looking
capabilities/metadata/notes values, and does not write `model_routes`, audit
rows, or uploaded content. Route import execution also requires CSRF, explicit
confirmation, and a non-empty audit reason. It re-parses and re-validates the
submitted upload or pasted content server-side, does not trust preview HTML or
client-side classification, and writes model route rows only after all rows
validate as supported create rows. Invalid, duplicate, conflict, or
update-classified rows block the entire import with no mutation. Successful
creates are audited through the route service. Route import preview/execution
does not call providers, does not store raw uploaded content, and changes future
model resolution only after confirmed local route rows are created. The
dashboard pricing import preview form also
requires CSRF, validates CSV/JSON/TSV rows with Decimal money values parsed from
strings, rejects unknown fields and secret-looking source/notes/metadata values, and
does not write `pricing_rules`, audit rows, or uploaded content. Dashboard
pricing import execution requires CSRF, explicit confirmation, and a non-empty
audit reason. It re-parses and re-validates the submitted upload or pasted
content server-side, does not trust preview HTML or client-side classification,
and writes pricing rows only after all rows validate as supported create rows.
Invalid, duplicate, overlapping, disabled, or update-classified rows block the
entire import with no mutation. Successful creates are audited through the
pricing service. Neither preview nor execution calls external pricing APIs or
providers, stores raw uploaded content, or accepts provider keys. The dashboard
FX import preview form requires CSRF, validates CSV/JSON rows with Decimal
rates parsed from strings, rejects unknown fields, invalid currency pairs,
same-currency pairs, invalid validity windows, non-positive rates, and
secret-looking source/note/metadata values, and does not write `fx_rates`, audit
rows, or uploaded content. Dashboard FX import execution requires CSRF, explicit
confirmation, and a non-empty audit reason. It re-parses and re-validates the
submitted upload or pasted content server-side, does not trust preview HTML or
client-side classification, and writes FX rows only after all rows validate as
supported create rows. Invalid, duplicate, conflict, or update-classified rows
block the entire import with no mutation. Successful creates are audited through
the FX service. FX import preview/execution does not call external FX APIs or
providers, does not accept provider keys, does not store raw uploaded content,
and changes future EUR conversion only after confirmed local FX rows are
created. Dashboard bulk key import preview requires an authenticated admin
session and CSRF token. It validates CSV/JSON key-creation rows, owner
references, optional cohort references, validity windows, hard quota fields,
allowlist policy fields, Redis rate-limit policy fields, Chat Completions
streaming live-burn policy fields, email delivery modes, upload size, row
count, and secret-looking input. It is preview-only: no
plaintext keys are generated, no `gateway_keys`, `one_time_secrets`,
`email_deliveries`, or audit rows are written, no Celery tasks are enqueued, no
email is sent, and no providers are called. Dashboard bulk key import execution
requires CSRF, explicit import confirmation, one-time plaintext display
confirmation when browser plaintext will be shown, and a non-empty audit
reason. It re-parses and re-validates the submitted upload or pasted content
server-side, creates gateway keys only after all rows validate, calls the
existing key service, and writes safe key-creation audit rows through that
service. Bulk execution supports `none`, `pending`, and `enqueue` email modes;
bulk `send-now` remains future work and is rejected without mutation. Generated
plaintext keys are shown exactly once on a no-cache result page for `none` and
`pending` rows, are suppressed for `enqueue` rows, and are not stored in
PostgreSQL, audit rows, logs, cookies, server-side sessions, URLs, email
delivery rows, or Celery payloads. Bulk `enqueue` creates encrypted
one-time-secret rows and pending email delivery rows, then queues Celery tasks
with IDs only; SMTP is not called in the admin HTTP request. Dashboard usage and audit CSV exports require an authenticated admin
session, CSRF token, explicit confirmation, and a non-empty audit reason. Export
generation writes a safe audit row, respects the current dashboard filters,
enforces configured row limits, and neutralizes CSV formula injection. Exports
contain metadata only: prompts, completions, raw request/response bodies, email
bodies, plaintext gateway keys, provider key values, token hashes, encrypted
payloads, nonces, password hashes, session tokens, SMTP passwords, and HMAC
secrets are excluded or redacted. Export generation does not mutate usage or
audit rows and does not call providers or external services. Dashboard key creation
only selects existing owners/cohorts, calls the existing key service, and writes
the service audit row. Dashboard key creation and rotation support explicit
email-delivery modes:

- `none` renders a no-cache result page that shows the newly generated plaintext
  key exactly once.
- `pending` creates a pending `email_deliveries` row linked to the encrypted
  one-time secret and still shows the plaintext key exactly once.
- `send-now` sends through `EmailDeliveryService`, records `sending` before
  SMTP, consumes the one-time secret only after SMTP success, records delivery
  status, and suppresses browser plaintext display. Possible SMTP-accepted
  finalization failures become `ambiguous` and are not retried automatically.
- `enqueue` creates a pending delivery row, enqueues the Celery task with IDs
  only, and suppresses browser plaintext display.

Existing pending or failed key email deliveries can be sent now or enqueued from
the email delivery detail page only while the linked one-time secret is present,
pending, unexpired, unconsumed, and valid for key email delivery. These actions
require CSRF plus explicit confirmation, never accept plaintext key input, never
display plaintext keys in the browser, and use the same `EmailDeliveryService`
or ID-only Celery task path as the CLI. Consumed, expired, missing, or
wrong-purpose one-time secrets fail safely; the operator must rotate the key and
create a new delivery instead of resending an old plaintext key. Deliveries in
`sending` or `ambiguous` state also fail closed; operators should confirm receipt
out of band or rotate the key.

Revoke and rotation also require an explicit confirmation field and
dashboard-side audit reason before the key service is called. Validity, hard
quota, usage-counter, and rotation changes call the existing key service and
write audit rows through the same service-layer behavior as the CLI. Dashboard
rotation never displays or resends the old plaintext key, and lost replacement
keys must be rotated again. Dashboard creation and rotation plaintext keys are
not stored in PostgreSQL key rows, audit rows, logs, cookies, server-side
sessions, URLs, email delivery rows, or Celery payloads. The service stores the
key HMAC and encrypted one-time-secret material only. Send-now and enqueue use
email/Celery as the selected secret delivery channel and therefore suppress
browser plaintext display. Celery task payloads contain IDs only, never
plaintext keys, email bodies, encrypted payloads, or nonces. Hard quota
limit updates affect PostgreSQL-backed lifetime cost, token, and request limits;
they do not reset used/reserved counters and are distinct from Redis operational
rate-limit policy. Usage-counter reset does not delete usage ledger rows, and
reserved-counter reset requires a second explicit confirmation because it is an
admin repair action for stale in-flight reservations. These key detail actions
never recover or send old plaintext keys.

## Operator Branding

The optional `SLAIF_BRANDING_DIR` override (see [Operator branding](branding.md))
is trusted-operator presentation input only:

- **Pre-login public assets, no rights:** the five fixed
  `/admin/branding/{style.css,logo,logo-compact,favicon,hero}` routes are
  registered literals (never request-selected paths), are readable before
  login, grant no authentication, write no session, and are not audited.
  Requesting them cannot create state or escalate access.
- **Bounded reader:** the directory must be a real (non-symlinked)
  directory; every component is opened no-follow from the filesystem root;
  slot files are opened relative to the verified directory descriptor with
  `O_NOFOLLOW` and non-blocking mode; only regular files within 256 KiB are
  read with before/after identity checks. Symlink, ancestor-swap, FIFO, and
  I/O-failure cases fall back to the packaged default and cannot block a
  worker. The application never creates, writes, or deletes directory
  entries.
- **Content validation:** CSS, SVG, and PNG are validated by strict
  stdlib-only checks (inert SVG allowlist, bounded noninterlaced 8-bit
  RGB/RGBA PNG with complete chunk CRCs, escape-free CSS without imports or
  remote/data resources) before any bytes are served; invalid slots fall
  back independently.
- **Response safety:** each branding response carries the correct
  `Content-Type`, `Cache-Control: no-cache`, and
  `X-Content-Type-Options: nosniff`; rejections are silent (no paths or
  content in logs or errors).
- **Unchanged boundaries:** authentication, CSRF, quota, accounting, audit,
  provider-credential isolation, and all `/v1` JSON/error semantics are
  untouched by branding; the operator directory must contain public assets
  only.

## Current Limitations

### Static module trust boundary

Client and server modules are statically registered under the common
`modules/` root but have unequal trust. Client modules cannot authenticate,
select routes, use databases or Redis, perform HTTP, or grant authority.
Server modules cannot receive the public bearer or directly mutate key, policy,
quota, or accounting state. Unknown identifiers and unsupported client/server
pairs fail closed before provider construction. The [module architecture
contract](module-architecture.md) is the current contributor boundary.

- Arbitrary old-key dashboard email resend actions are not implemented.
  Bulk key send-now execution is not implemented; bulk dashboard execution
  currently supports `none`, `pending`, and `enqueue`.
  Email-delivery mutation pages are limited to existing one-time-secret-backed
  send-now/enqueue actions.
  Owner, institution, and cohort delete/anonymization workflows are not
  implemented yet. Usage and audit pages remain metadata-only except for
  audited CSV export controls.
  External FX refresh workflows are future work.
- Docker Compose packaging and an optional Nginx example are included for
  local/development service layout and reverse-proxy guidance. They are not a
  production certification; production operators must replace all secrets, run
  migrations explicitly, use HTTPS, and keep `/readyz` and `/metrics` internal
  or allowlisted.
- Native Anthropic API support is not implemented.
- Responses API support is limited to text-output `POST /v1/responses` with
  URL/data URL image input, URL/data URL file input, typed SSE streaming for
  stateless requests, non-streaming local function/custom tools, non-streaming
  stored create, owned previous-response chaining, owned retrieve/delete, and
  owned input-item listing through safe response-reference metadata, plus
  bounded non-streaming text-focused compact and the first ownership-checked
  conversation reference foundation, and ownership-checked Conversation item
  proxying, and ownership-checked Conversation metadata update;
  hosted Responses tools other than the exact bounded OpenAI `web_search`
  contract, background mode,
  cancel/list routes, file IDs, `/v1/files`, file
  search/retrieval tools, audio input/output, image generation, and multimodal
  Responses output remain future work under `docs/responses-compatibility.md`.
- Standalone `POST /v1/embeddings` is implemented only as the bounded current
  surface: it requires separate key endpoint permission and explicit
  route/model `embeddings` capability; optional `dimensions` additionally
  requires `embeddings_dimensions=true`. Requests use PostgreSQL
  reservation/finalization and canonical OpenAI forwarding, while OpenRouter
  fails closed. Input strings, token arrays, embedding vectors, and raw
  JSON/provider bodies are not stored or logged. This does not imply support
  for every Embeddings field or provider.
- Slack/PagerDuty-specific alert integrations are not implemented yet.
- This project has not completed a formal certification, compliance audit, or
  penetration test.
## External-tool accounting hold safety

Held external-tool accounting state is PostgreSQL truth. It retains the full
reservation and blocks authentication/quota admission until an audited manual
operator reconciliation completes. Hold metadata contains only versioned
low-cardinality reason/evidence facts and timestamps; no provider/tool content,
credentials, URLs, prompts, responses, arguments, results, or diagnostics are
accepted. Scheduled inspection and webhook alerts are read-only for holds.

For operator-defined `openai_compatible` backends, only a validated secret
environment-variable name is stored; the bearer value is read server-side and
never accepted from client, CLI, admin JSON, HTML, logs, or audit metadata.
Generic HTTP requires explicit audited acknowledgement because credentials and
content cross the LAN unencrypted. Redirects are disabled, and the generic
runtime gains no hosted-tool or OpenRouter cost authority.

## Reviewed accounting recovery (admin console, 216)

The admin console accounting operations area (G14) exposes four bounded
read-only candidate views and reviewed recovery actions over the existing
reconciliation/hold services. Its security boundary:

- Views and previews are available to every signed-in admin and write
  nothing (dry-run previews create no audit/ledger/counter rows). The
  confirm-and-apply step requires the authenticated user's EXISTING
  `superadmin` role - one of the targeted role boundaries in the current
  system (see "Admin Web Sessions And CSRF" above); there is no automatic
  elevation and no promote command, so a superadmin is created explicitly,
  either through the CLI (`admin create --superadmin`) or through the
  console's create-account form with its explicit privileged-role
  acknowledgement. See
  [`runbooks/admin-access.md`](runbooks/admin-access.md).
- Every state-changing form is CSRF-protected. The preview signs a
  bounded, escape-budgeted STATELESS signed review token bound to
  the admin, the session, its 15-minute expiry, and the sealed source
  facts (there is no durable consumption store); apply verifies the
  signed facts, so posted
  values confer nothing, and re-locks all reviewed rows and linked
  gateway keys under fresh canonical locks before comparing the sealed
  full-precision source fingerprints. Any included relevant-source
  change refuses and rolls back the WHOLE selection; a single
  already-resolved row is a safe already-resolved outcome with no
  duplicate effect.
- A lost commit acknowledgement is reported as UNCONFIRMED: the
  commit may have committed or rolled back, and this is explicitly
  NOT a rollback promise; the operator must verify row state and
  audit before acting again (a controlled ack-loss test proves the
  durable-committed case, but not every fault commits).
- Unknown final cost stays held and fenced; no usage reset, generic
  release, or unblock primitive is exposed (the fences view is
  read-only). Manual finalize values carry `operator_asserted`
  provenance and are never presented as provider-verified evidence.
- Credential-shaped values (manual fields, model metadata, picker
  options) are refused or withheld with the existing pure alias guards
  before seal, render, or audit; raw machine units remain the source of
  truth for fingerprints and sort keys.

No schema migration, no new RBAC model, and no change to the CLI
`reconcile-*` commands accompany this surface.

## Administrator account management (admin console, 218)

The admin console accounts area (G17) exposes authenticated list,
create, and password-reset workflows over the shared `AdminService`. Its
security boundary:

- Every account view and action first passes the existing authenticated
  page/action context and then requires the authenticated user's EXISTING
  `superadmin` role - a per-request server-side gate (an ordinary `admin`
  receives a fixed 403 on every account surface; hiding the link is not
  the gate). The existing dashboard-off gate, login rate limiting, and
  CSRF protection apply unchanged.
- Create defaults to an ordinary `admin`; only the admin-versus-superadmin
  role choices exist. Explicit confirmation is required for EVERY create,
  with an additional explicit privileged-role acknowledgement for
  superadmin. No browser bootstrap, no silent auto-elevation, and no
  promotion path: the first superadmin of a deployment (and offline
  break-glass access) remains the CLI's.
- Reset acts on an exact existing target entered from a list row link that
  is bound to its server-derived fixed UUID; a conflicting browser-supplied
  target is refused, the target identity is server-derived and re-fetched
  on validation recovery, and the explained all-session consequence is
  shown before confirmation. Exact password bytes are used (nonempty, at
  most 128 characters, no trimming/normalization, no minimum length, no
  strength policy); passwords are never redisplayed on success or failure,
  put in URLs/audit/logs, or returned as hashes; only the Argon2id hash
  persists.
- One shared transaction commits the fresh locked target's new hash, the
  revocation of ALL of that target's existing sessions, and the
  actor/target/reason audit entry (an audit failure rolls everything back;
  a generic commit/connection fault is an honest outcome-unconfirmed
  state, not a rollback promise). Login obtains the fresh locked row before
  password verification and uses fresh ORM values, so a login based on the
  superseded password cannot escape session revocation after reset.
  Self-reset deliberately revokes the actor's own session, clears the
  cookie, and returns to safe login with a secret-free outcome. Sessions
  already running a request are NOT recalled.
- Free-text inputs (reason/name/email) matching a known incoming
  authentication value are refused before persistence and withheld on
  every error re-render (no echo); the reset-audit User-Agent is masked
  with the existing pure masker composition. Fault paths use fixed
  secret-free outcomes: no raw exception/SQL parameter/hash traceback text
  is logged or rendered, and only the known duplicate-email condition may
  claim "email already exists".
- The CLI `admin create`, `admin reset-password`, and `admin list` keep
  their commands, defaults, and outputs; `reset-password` shares the same
  transactional session-revocation behavior through the same shared
  service (one implementation, no second weaker reset) and preserves its
  honest offline actor/reason provenance.

No schema migration, no key-policy migration, no new RBAC model, and no
dependency or accounting change accompany this surface.


### Visible reasoning versus replay authority

Policy-validated visible reasoning with absent, null, or accepted empty
`encrypted_content` is ordinary metered input, even when it carries an `id`.
It creates no opaque replay authority and requires no encrypted-reference
lookup. Both replay extraction modes use this boundary. Nonempty encrypted
reasoning and actual tool/compaction references still require same-key
ownership. Verified plain client-tool history is portable, while opaque
reasoning/compaction retains its route/provider/model binding; this distinction does not
allow unknown opaque references or tools to bypass verification.


## Isolated demo snapshot handoff

The fake-admin dashboard uses independently verified sanitized copies with a
bounded lifetime. Cleanup retains a verified copy that has never issued a
browser session while its account is enabled at the recorded credential
generation and the copy has not expired. This preserves the first browser
handoff without extending the copy lifetime. Once issued sessions are released,
or the account is disabled/reset, or the copy expires, the existing cleanup
rules apply. No role grants or normal gateway key policy change. See
[the demo-admin runbook](demo-admin.md).
