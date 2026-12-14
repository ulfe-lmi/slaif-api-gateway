# Configuration

> **Authority:** Current Settings and operator configuration reference
> **Template:** `.env.example` is a curated local baseline, not an exhaustive catalog

For first-time local setup, see the [QUICKSTART](../QUICKSTART.md) and the
detailed [first-time operator guide](first-time-operator-guide.md). For
RC-beta release scope and the release checklist, see
[`rc-beta.md`](rc-beta.md) and the dated [verification index](verification/README.md).
For the canonical RC2 target and the current implemented / explicitly
deferred / unsupported-by-policy classification, see
[`rc2-feature-scope.md`](rc2-feature-scope.md).

This gateway is configured with environment variables. Secrets should come from
environment variables, a deployment secret manager, or Docker secrets. The root
`.env.example` file is a safe Docker Compose-oriented template only; it must not
contain real credentials. A copied `.env` file is clear-text local runtime
configuration and must not be committed.

Migrations are explicit operator actions. The application and `/readyz` do not
run migrations on startup.

The checked-in `.env.example` is intentionally local-development friendly:
Redis rate limiting is enabled, logs are DEBUG level, and log output is readable
instead of structured JSON. This makes first-time Docker setup and local
diagnosis easier. Production deployments should usually set:

```env
LOG_LEVEL=INFO
STRUCTURED_LOGS=true
GUNICORN_LOG_LEVEL=info
CELERY_LOG_LEVEL=INFO
```

## Required Production Secrets

Production requires strong, non-placeholder values for:

- `TOKEN_HMAC_SECRET_V1`, or the version matching `ACTIVE_HMAC_KEY_VERSION`
- `ADMIN_SESSION_SECRET`
- `ONE_TIME_SECRET_ENCRYPTION_KEY`
- `OPENAI_UPSTREAM_API_KEY` and/or `OPENROUTER_API_KEY` when those providers are enabled
- `SMTP_PASSWORD` when the configured SMTP server requires authentication

`ONE_TIME_SECRET_ENCRYPTION_KEY` must be base64url-encoded 32-byte key material.
`ONE_TIME_SECRET_KEY_VERSION` labels newly encrypted one-time-secret rows and
defaults to `v1`; it is metadata, not replacement key material. Operators must
retain every encryption key version needed by unconsumed rows during rotation.
Rotate any provider or SMTP secret that is accidentally committed, logged, or
shared.

## Local Coding route configuration

The exact `local-coding-v1` route is selected only when its complete route
contract is present and the provider kind is `openai_compatible`. The provider
row references a separate Local service Bearer through its environment-variable
name; the public Gateway Bearer is never reused. Signed routes additionally
use distinct `LOCAL_CODING_SIGNING_SECRET_V1` and
`LOCAL_CODING_IDENTITY_DERIVATION_SECRET_V1` values, each validated as bounded
visible-ASCII secret material and kept distinct from provider, Gateway-key,
admin-session, and one-time-secret roles. The signed contract is
`single_worker` with the exact `process_local_inclusive_horizon_fail_closed`
replay mode. The Gateway declares this metadata; the Local peer owns admission
and storage. The peer retains each accepted SHA-256 nonce digest through the
inclusive effective horizon `max(admission_time + replay_ttl_seconds,
signed_timestamp + clock_skew_seconds)`, reclaims only strictly later, never
evicts a live digest, fails closed on bounded-store exhaustion or unsafe
wall-clock observation, and keeps known replay distinct. Signed routes require
explicit `clock_skew_seconds` and `replay_ttl_seconds` values (reviewed peer
default 60/60); the Gateway validates those declared assertions but cannot
verify the peer's out-of-band configuration, and it does not claim
restart-persistent or multi-worker replay protection. Server module version
`2` records the replay-behavior change without changing the `local-coding-v1`
contract ID or the identity-v1 wire.
The corresponding version labels are `LOCAL_CODING_SIGNING_KEY_VERSION` and
`LOCAL_CODING_IDENTITY_KEY_VERSION`; both remain explicitly versioned as `1`
for this contract.

## Generating Local Runtime Secrets

For local setup or initial self-hosted bootstrap, use the CLI to generate one
server runtime secret at a time:

```bash
slaif-gateway secrets generate hmac --version 1
slaif-gateway secrets generate admin-session
slaif-gateway secrets generate one-time
```

Without `--write`, each command prints only the generated value to stdout. To
update a local env file safely, copy `.env.example` first and write each target
variable explicitly:

```bash
cp .env.example .env
slaif-gateway secrets generate hmac --version 1 --env-file .env --write
slaif-gateway secrets generate admin-session --env-file .env --write
slaif-gateway secrets generate one-time --env-file .env --write
slaif-gateway secrets validate-env --env-file .env
```

Targets:

- `secrets generate hmac --version 1` writes `TOKEN_HMAC_SECRET_V1`.
- `secrets generate admin-session` writes `ADMIN_SESSION_SECRET`.
- `secrets generate one-time` writes `ONE_TIME_SECRET_ENCRYPTION_KEY`.
- `secrets validate-env` checks that the active HMAC secret, admin session
  secret, and one-time encryption key are configured without printing values.

`--write` intentionally writes generated runtime secrets into the local
clear-text dotenv file for bootstrap convenience. It preserves comments and
unrelated env lines, replaces blank or placeholder values, and appends the
variable if it is missing. It refuses `.env.example` and refuses to replace an
existing non-placeholder value unless `--force` is supplied.
`--force` prints only safe rotation warnings: replacing an HMAC secret can
invalidate keys signed with that version, replacing `ADMIN_SESSION_SECRET` logs
admins out, and replacing `ONE_TIME_SECRET_ENCRYPTION_KEY` can make pending
encrypted one-time deliveries undecryptable.

The `.env` file remains local operator configuration and must not be committed.
On shared systems, run `chmod 600 .env` so other local users cannot read it. The
generator is not a complete secret-management system; production deployments
should use deployment secret managers, Docker secrets, or equivalent controls
where appropriate.

## Client Vs Upstream Provider Keys

Training users configure the standard OpenAI client variables:

```bash
export OPENAI_API_KEY="sk-slaif-..."
export OPENAI_BASE_URL="https://api.ulfe.slaif.si/v1"
```

`OPENAI_API_KEY` is a gateway-issued key from this service. It is not the real
OpenAI provider secret.

The server uses `OPENAI_UPSTREAM_API_KEY` for the actual OpenAI provider key.
Do not set the gateway's upstream provider secret as `OPENAI_API_KEY` in the
server environment. OpenRouter uses `OPENROUTER_API_KEY`.

When `APP_ENV=production`, enabled built-in providers require configured
non-placeholder upstream secrets. `OPENAI_API_KEY` is validated as a client-side
variable name boundary: values that look like real upstream provider keys fail
startup with a safe error directing operators to `OPENAI_UPSTREAM_API_KEY`.
Gateway-looking or placeholder `OPENAI_API_KEY` values are not copied into
provider settings.

`OPENAI_ADMIN_DISCOVERY_API_KEY` is reserved for admin-only discovery and
proposal workflows such as `slaif-gateway provider-catalog propose openai` and
the existing OpenAI-assisted catalog proposal commands. It must not be reused
as a client gateway key and it must not be renamed to `OPENAI_API_KEY`.

## App And Gateway Keys

- `APP_ENV` controls environment-sensitive defaults such as production readiness
  details and metrics protection.
- `APP_BASE_URL` is the local app base URL.
- `PUBLIC_BASE_URL` is the user-facing OpenAI-compatible base URL and should
  usually include `/v1`.
- `GATEWAY_KEY_PREFIX` controls newly generated gateway key prefixes.
- `GATEWAY_KEY_ACCEPTED_PREFIXES` controls accepted prefixes and must include the
  active generation prefix.
- `ACTIVE_HMAC_KEY_VERSION` selects which versioned HMAC secret new keys use.
- `TOKEN_HMAC_SECRET_V1` stores the server-side HMAC pepper for version 1.
- `TOKEN_HMAC_SECRET` is a legacy/non-production fallback for version 1 only.

Gateway-key request policy separates models from endpoints:

- allowed models are route-backed model IDs such as `gpt-4o-mini`;
- allowed endpoints are implemented `/v1` paths such as `/v1/models` and
  `/v1/chat/completions`;
- `/v1/responses` is implemented for the bounded Responses text-output subset,
  including non-streaming stored create when explicitly enabled, and still
  requires explicit route capability and pricing metadata;
- legacy `/v1/completions` is rejected until implemented.

Admins can edit this policy from a key detail page with **Update Request
Policy**. The same validation is used by service and CLI workflows: endpoint
values must be implemented `/v1` paths, explicit model values must not be
endpoint paths, and explicit models must match existing enabled routes.

## OIDC identity foundation

The repository contains an OIDC authorization-code/PKCE service and
`oidc_identities` persistence foundation, but no current API, admin route,
template, or CLI command wires it into login. Local admin sessions remain the
implemented authentication path. These settings are therefore disabled
foundation inputs, not a deployment-ready SSO contract:

- `OIDC_ENABLED=false` keeps the service disabled.
- `OIDC_ISSUER_URL` is the expected issuer and discovery base URL.
- `OIDC_CLIENT_ID` is the configured client/audience identifier.
- `OIDC_CLIENT_SECRET` is environment-sourced secret material and must never be
  persisted or logged.
- `OIDC_REDIRECT_URI` is the registered callback URI for a future wired flow.
- `OIDC_SCOPES` defaults to `openid profile email`.
- `LOCAL_ADMIN_FALLBACK=true` is reserved for the intended fallback policy;
  changing it does not currently replace or disable local admin login.

Do not enable or advertise OIDC/SSO from these settings alone. Runtime wiring,
state/nonce storage, identity linking, session creation, operator UX, failure
handling, and integration/browser evidence are required first.

## Database Configuration

- `DATABASE_URL` is the SQLAlchemy async PostgreSQL URL.
- `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`,
  `DATABASE_POOL_TIMEOUT_SECONDS`, and `DATABASE_POOL_RECYCLE_SECONDS` configure
  SQLAlchemy async engine pooling.
- `DATABASE_POOL_PRE_PING` is enabled by default so stale pooled connections are
  checked before use.
- `DATABASE_CONNECT_TIMEOUT_SECONDS` is passed to asyncpg connection setup.
- `DATABASE_STATEMENT_TIMEOUT_MS` is optional; when set, each asyncpg connection
  receives a PostgreSQL `statement_timeout` server setting.

CLI DB commands and service workflows create explicit settings/sessionmaker
instances. Engines are not created at import time.

The checked-in `.env.example` uses the Docker Compose hostname `postgres` inside
containers and publishes the container's PostgreSQL port on host port `15432` by
default through `POSTGRES_HOST_PORT`. For host-local development outside Compose,
use a localhost URL such as
`postgresql+asyncpg://slaif:slaif@localhost:15432/slaif_gateway`, or set
`POSTGRES_HOST_PORT` to match your local port plan.

## Redis And Rate Limiting

Redis is used for operational throttling and Celery broker state. PostgreSQL
remains the hard quota and accounting source of truth.

- `REDIS_URL` configures Redis access.
- `ENABLE_REDIS_RATE_LIMITS` enables request, estimated-token, and concurrency
  throttles for supported `/v1` traffic.
- `REDIS_CONNECT_TIMEOUT_SECONDS` and `REDIS_SOCKET_TIMEOUT_SECONDS` bound Redis
  operations.
- `DEFAULT_RATE_LIMIT_REQUESTS_PER_MINUTE`,
  `DEFAULT_RATE_LIMIT_TOKENS_PER_MINUTE`, and
  `DEFAULT_RATE_LIMIT_CONCURRENT_REQUESTS` provide global defaults when key
  metadata does not override them.
- `RATE_LIMIT_FAIL_CLOSED` controls Redis failure behavior. When unset,
  production fails closed and development/test fails open.
- `RATE_LIMIT_CONCURRENCY_TTL_SECONDS`,
  `RATE_LIMIT_CONCURRENCY_HEARTBEAT_SECONDS`, and
  `RATE_LIMIT_CONCURRENCY_TTL_GRACE_SECONDS` control active concurrency slot
  cleanup and stream heartbeats.
- `LAZY_THROTTLING_MAX_WAIT_SECONDS` (default 120),
  `LAZY_THROTTLING_MAX_WAITING_PER_KEY` (default 16),
  `LAZY_THROTTLING_MAX_WAITING_TOTAL` (default 256), and
  `LAZY_THROTTLING_WAITING_LEASE_TTL_SECONDS` (default 300) bound the optional
  per-key lazy (waiting) throttling policy for Chat Completions and Responses:
  operator ceilings for a key's maximum wait seconds and maximum waiting
  requests, a deployment-wide waiting cap, and the Redis waiting-lease expiry
  for crashed-waiter recovery. They only bound key policies when Redis rate
  limiting is enabled; they do not enable waiting for any key by themselves,
  and waiting is always off unless an operator explicitly stores a wait policy
  on an individual key. The key-form defaults when an operator selects wait
  mode are 30s maximum wait and 2 waiting requests. The configured maximum
  wait is the ADMISSION budget: it bounds every pre-admission wait step
  (disconnect probes, deadline checks, revalidation, limiter re-attempts, and
  sleeps). Once the wait loop ends (admission or deadline), final opaque-ID
  bookkeeping (lease and slot release) runs under its own small per-ID bound
  (5 seconds each), cleanup only — it grants no extra admission eligibility
  or provider work, and the bounded Redis lease/slot TTLs remain the
  crash/outage backstop. Waiting precedes provider execution. To avoid
  disconnecting before completion, clients and proxies should allow for
  request validation, the admission wait (up to the key's configured maximum
  wait), provider inference, and the bounded final cleanup. Only a disconnect
  while waiting is canceled before any provider call; once admitted, the
  request runs to completion under the existing post-call accounting. A
  shorter client or proxy timeout may end the connection before completion,
  including while the request is already executing.

The checked-in `.env.example` uses the Docker Compose hostname `redis` inside
containers and publishes the container's Redis port on host port `16379` by
default through `REDIS_HOST_PORT`. It enables Redis rate limiting for local
Docker with conservative request and concurrency defaults. Blank
`DEFAULT_RATE_LIMIT_*` values mean no global throttle for that dimension unless
the gateway key has its own rate-limit policy; token-rate defaults are therefore
left unset until an operator chooses them. For host-local development outside
Compose, use a localhost URL such as `redis://localhost:16379/0`, or set
`REDIS_HOST_PORT` to match your local port plan.

Verify the runtime setting without printing secrets:

```bash
docker compose exec -T api python - <<'PY'
from slaif_gateway.config import get_settings
s = get_settings()
print("ENABLE_REDIS_RATE_LIMITS:", s.ENABLE_REDIS_RATE_LIMITS)
print("REDIS_URL set:", bool(s.REDIS_URL))
PY
```

Choose `RATE_LIMIT_FAIL_CLOSED` deliberately in production. Redis rate limits
are operational throttles; PostgreSQL quota and accounting remain authoritative.

## Chat Completions Streaming Live-Burn Settings

Streaming live-burn margin settings apply to the implemented Chat Completions
and Responses streaming subsets. Chat uses `/v1/chat/completions` with
`stream=true`; Responses uses the stateless text-output `/v1/responses`
streaming subset only. These settings do not enable background mode, cancel,
response listing, Responses audio, or stateful Responses streaming.

Per-key metadata defaults to enabled monitoring with zero margins:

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

Admins can configure this per key from the key creation page, the key detail
page's separate Chat streaming live-burn update form, or the matching CLI flags
and `keys set-chat-streaming-live-burn` command. Those operator surfaces share
service-layer validation, require an audit reason for updates, and preserve
unrelated key metadata such as Redis rate-limit policy. When monitoring is
disabled, the dashboard greys and disables only the Chat live-burn margin
fields; hard quota and Redis rate-limit fields remain independent.

Positive margins stop streams early before the quota boundary, zero margins
stop near the estimated boundary, and negative margins allow bounded estimated
overrun. If monitoring is disabled for a key, stored margins are preserved but
ignored at runtime. Cost and token thresholds are enforced independently.

| Setting | Default | Purpose |
| --- | ---: | --- |
| `CHAT_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER` | `1.15` | Multiplier applied to provisional visible-output token estimates. |
| `CHAT_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR` | `1000000` | Absolute bound for per-key positive or negative cost margins. |
| `CHAT_STREAMING_LIVE_BURN_MAX_ABS_TOKEN_MARGIN` | `1000000000` | Absolute bound for per-key positive or negative token margins. |
| `RESPONSES_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER` | `1.15` | Multiplier applied to provisional visible-output token estimates for the supported Responses typed-SSE streaming subset. |
| `RESPONSES_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR` | `1000000` | Absolute bound for per-key positive or negative Responses streaming cost margins. |
| `RESPONSES_STREAMING_LIVE_BURN_MAX_ABS_TOKEN_MARGIN` | `1000000000` | Absolute bound for per-key positive or negative Responses streaming token margins. |
| `CODEX_ABSOLUTE_MAX_INPUT_TOKENS` | `1050000` | Operator ceiling for estimated input/context exposure, used only by fully gated Codex Responses routes with valid numeric route metadata. |
| `CODEX_ABSOLUTE_MAX_OUTPUT_TOKENS` | `128000` | Operator ceiling for effective output exposure, used only by fully gated Codex Responses routes with valid numeric route metadata. |

Live estimates are provisional only and are not invoice-grade billing truth.
PostgreSQL remains authoritative for hard quota/accounting, Redis or in-memory
live state remains temporary operational state, and final provider usage/cost
remains authoritative when available. The estimator counts streamed generated
Chat Completions text deltas and discards them; prompts, completions, streamed
chunks, tool arguments, media payloads, raw request bodies, and raw response
bodies must not be stored or logged.

`CHAT_ALLOW_STREAMING_AUDIO_OUTPUT` must remain `false`. Current configuration
validation rejects `true` because streaming audio output does not yet have the
required live-burn accounting coverage.

## Provider Configuration

- `OPENAI_UPSTREAM_API_KEY` supplies the OpenAI provider key.
- `OPENROUTER_API_KEY` supplies the OpenRouter provider key.
- `FACIAL_SCORING_API_KEY` supplies the reviewed `facial_scoring` module key
  when that operator-configured module route is enabled.
- `ENABLE_OPENAI_PROVIDER` and `ENABLE_OPENROUTER_PROVIDER` toggle provider
  availability at configuration level.

In production, an enabled built-in provider cannot start with a missing,
placeholder, whitespace-containing, or implausibly short provider secret.
Validation messages name only the environment variable, never the configured
value.

The `provider_configs` table stores provider metadata and environment variable
names such as `OPENAI_UPSTREAM_API_KEY`; it does not store provider secret
values. Admin dashboard provider config forms create, edit, enable, and disable
metadata rows by referencing environment variable names only; they do not accept
actual provider key values. Model routes, pricing, and FX rates are configured
through CLI/database metadata and the implemented admin metadata forms; those
forms do not accept provider key values or call upstream providers.

For the facial scoring module, use provider slug `facial_scoring`, kind `module`,
an operator-selected origin with HTTPS preferred. An internal HTTP origin is
permitted only through the existing explicit insecure-HTTP confirmation with a
non-empty audit reason and an operator-controlled firewall/reverse-proxy
boundary; it must not be exposed publicly. Use `FACIAL_SCORING_API_KEY`,
timeout metadata, and `max_retries=0`. Create one exact `/v1/chat/completions`
route for public model `facial-manipulation-scoring` with
`facial_scoring_chat_completion_capabilities()` serialized under
`capabilities.chat_completions`. The route and fixed-request pricing row are
operator activation steps; this configuration does not perform a live score
request or probe the service during setup.

Separately, one explicitly human-authorized native smoke used a disposable
synthetic image and a transient testing credential outside the repository. It
returned HTTP 200 with the native `unscorable` result and reason
`no_face_detected`. This is `PASS` evidence for credential acceptance,
multipart transport, and safe native response-shape handling only. It does not
qualify a positive score, model accuracy, authenticity, calibration, gateway
end-to-end behavior, certification, production readiness, or an SLA; no
credential, service address, image, data URL, or raw request/response is part
of the repository record.

A non-secret metadata example is:

```text
provider = facial_scoring
kind = module
base_url = <operator-selected-origin>
api_key_env_var = FACIAL_SCORING_API_KEY
timeout_seconds = 30
max_retries = 0
route.requested_model = facial-manipulation-scoring
route.endpoint = /v1/chat/completions
route.supports_streaming = false
route.capabilities.chat_completions = facial_scoring_chat_completion_capabilities()
pricing.currency = EUR
pricing.request_price = 0
pricing.input_price_per_1m = 0
pricing.output_price_per_1m = 0
```

The fixed `0 EUR` request price does not make the route unlimited: normal
request/rate/concurrency controls, PostgreSQL reservation/finalization/release,
quota limits, key revocation and expiry, audit logging, and failed-attempt
handling remain active. Current facial-module evidence is mocked HTTP plus
PostgreSQL gateway qualification, with one explicitly authorized live native
smoke. That smoke returned HTTP 200 and the sanitized native
`unscorable/no_face_detected` result; it does not establish a positive score,
model accuracy, authenticity, calibration, gateway end-to-end qualification,
certification, production readiness, or an SLA.

## Configured Completion Service Profiles

For Responses language-model backends, `UPSTREAM_LLM_PROFILES_FILE` selects a
strict, immutable upstream compatibility registry (empty uses bundled
pass-through, llama.cpp/Qwen and native-vLLM presets). Routes pin one profile
by ID, revision and digest; external edits require worker restart and audited
route-pin updates. See the [configurable upstream LLM adapter](upstream-llm-adapter.md)
for available operations, setup, semantic tradeoffs and rollback. This setting
is distinct from client syntax presets and the completion-service setting below.

`COMPLETION_SERVICE_PROFILE_DIR` defaults to empty (bundled JSON profiles).
An absolute operator-owned directory can provide strict `<profile-id>.json`
files for the shared facial-scoring/ZAP-IT adapter. Files must be regular,
non-symlink, at most 64 KiB and not group/world-writable. Unknown fields,
unsafe IDs, paths, credential references and mapping modes fail closed.
Profiles are cached per worker; edits require worker restart.

The `completion_service` route selector is `{"version": 1, "profile":
"zap-it-v1"}` for ZAP-IT, or `facial-scoring-v1` for facial scoring. It
requires `kind=module`, an exact non-streaming `/v1/chat/completions` route
and fixed-request pricing. Existing providers without a selector resolve through bundled JSON binding
data. The shared `json_fields` response mapper selects text and optionally one
base64 PNG/JPEG/WebP using bounded JSON pointers and configured response/image
byte limits; service names are not dispatch conditions. `FACIAL_SCORING_API_KEY` and `ZAP_IT_API_KEY`
are separate server-side environment references, never client keys. See
[completion services](completion-services.md) for limits, setup and SDK examples.

## OpenAI Assisted Catalog Proposals

The admin-only proposal generator uses a separate discovery key:

- `OPENAI_ADMIN_DISCOVERY_API_KEY` is the default environment variable read by
  `slaif-gateway openai-assisted pricing-proposal` and
  `slaif-gateway openai-assisted route-proposal`, and by the authenticated
  admin dashboard pages under `/admin/openai-assisted`.
- `OPENAI_ASSISTED_CATALOG_MODEL` defaults the proposal model when `--model` is
  omitted or when the dashboard form keeps the default. Operators can override
  it per CLI command with `--model` or per dashboard proposal form.

This key is only read when an operator explicitly runs the proposal CLI command
with `--acknowledge-llm-proposal-risk` or submits the dashboard proposal form
after checking the required acknowledgement. It is not used by gateway user
traffic, is not read from provider config rows, is never displayed in the
dashboard, and must not be named `OPENAI_API_KEY`. `OPENAI_API_KEY` remains the
OpenAI-compatible client variable for gateway-issued user keys.

The proposal commands and dashboard pages call OpenAI Responses with web search
restricted to official OpenAI domains where possible, ask for strict JSON,
validate the JSON locally, and render TSV proposal content. They do not mutate
`pricing_rules` or `model_routes`; import remains a separate
preview/confirm/audit workflow through the existing pricing and route import
pages. The dashboard result page is no-cache and can post a generated TSV
directly into the existing import preview route when it fits the configured
pricing or route import byte limit. That bridge is preview-only; execution still
requires the existing confirmation checkbox plus audit reason and server-side
re-validation. The result page must not store generated TSV in PostgreSQL,
cookies, audit rows, or server-side sessions, and it must not store raw model
responses, raw webpage text, prompts, completions, cookies, sessions, CSRF
tokens, provider keys, encrypted payloads, nonces, or raw request/response
bodies. Dashboard proposal generation is synchronous in the current
implementation and uses the service HTTP timeout; use the CLI if an operator
wants to run proposal generation outside a browser request.
Generated OpenAI pricing rows are operator-reviewed local accounting
assumptions, not authoritative provider pricing or invoice-grade guarantees.
Request, token, output, model, and rate limits remain important controls even
when local cost limits are configured.

## OpenAI Completions Catalog Bootstrap

For the implemented OpenAI-compatible Completions flow, operators should seed
local OpenAI Chat Completions metadata with:

```bash
slaif-gateway bootstrap openai-completions-catalog \
  --pricing-file local-openai-pricing.csv \
  --apply
```

Setting `OPENAI_UPSTREAM_API_KEY` only makes the upstream provider secret
available. It does not create provider, route, or pricing rows. `/v1/models`
does not query OpenAI live; it lists local enabled, visible routes filtered by
the gateway key policy. With no local routes, `/v1/models` returns
`{"object":"list","data":[]}`. With no pricing row, cost-limited requests fail
closed.

The command creates or verifies:

- provider metadata for `provider=openai`, storing only the
  `OPENAI_UPSTREAM_API_KEY` env var name by default;
- exact visible routes for curated `/v1/chat/completions` model IDs;
- local pricing rows from an operator-controlled CSV.

For first-time local wiring checks only, operators may use explicit placeholder
mode:

```bash
slaif-gateway bootstrap openai-completions-catalog \
  --pricing-mode placeholder \
  --confirm-placeholder-pricing \
  --apply
```

The required pricing CSV columns are:

```text
provider,model,endpoint,currency,input_price_per_1m,output_price_per_1m
```

`--pricing-mode require-file` is the default and fails closed if any selected
catalog model is missing a pricing row. `--pricing-mode placeholder` requires
`--confirm-placeholder-pricing`, creates rows marked as placeholder assumptions,
and is for smoke tests only. Placeholder prices are not real pricing and must
not be used for production accounting.

`--include-legacy-models` adds older chat models from the curated catalog.
`--include-legacy-completions` is rejected because `POST /v1/completions` is not
implemented yet. Responses API configuration is separate and out of scope for
this bootstrap command.

## Request Caps

`CHAT_COMPLETION_EXTENSIONS_JSON` (default blank/disabled) configures optional
Chat generation fields for exact generic `openai_compatible` provider slugs.
The JSON maps a field name to `{"providers":["lan-qwen"],"value":RULE}`.
`RULE` uses the existing bounded compatibility value grammar (`boolean`,
bounded `integer`/`number`/UTF-8 `string`, finite `enum`, closed `object`,
bounded `array`, `null`, or `one_of`). An object lists `fields`, each with
`required` and `value`; undeclared nested names are rejected. See the
[Tribonian configuration example](../examples/tribonian/README.md) for
`chat_template_kwargs.enable_thinking` and whole-document/output sizing.

Configuration is bounded to 65,536 UTF-8 bytes, 16 fields and 32 exact provider
slugs per field, plus the existing rule depth/node/value ceilings. Duplicate
JSON keys, invalid shapes, core-field overrides, authority-bearing names, and
the built-in OpenAI/OpenRouter providers refuse startup. Field values are
validated before admission; provider scope is checked after route resolution
and again after lazy waiting, before pricing, reservation, or forwarding.
Accepted values are preserved and conservatively counted in input estimates,
including scalar extensions. This is not arbitrary passthrough or hosted-tool
authorization. Recreate/restart processes to load configuration changes.

- `DEFAULT_MAX_OUTPUT_TOKENS` is injected when a supported request omits output
  token controls.
- `HARD_MAX_OUTPUT_TOKENS` clips valid positive output requests above the configured maximum; explicit smaller values are preserved. Pricing and quota reserve the clipped value, not the original larger request or the default.
- `HARD_MAX_INPUT_TOKENS` rejects requests whose estimated input is too large.
  For Chat Completions, this estimate includes message content plus
  conservative serialized-size estimates for provider-forwarded non-message
  object/list fields such as `tools`, `functions`, and `response_format` JSON
  schemas.

These caps protect hard quota reservation by bounding worst-case usage before
upstream forwarding.

Chat Completions also has explicit per-field validation before Redis rate
limiting, route resolution, pricing lookup, quota reservation, or provider
forwarding. Defaults:

| Setting | Default | Applies to |
| --- | ---: | --- |
| `CHAT_MAX_CHOICES_PER_REQUEST` | `4` | Maximum `n` choices for one Chat Completions request when the route enables multiple choices |
| `CHAT_MAX_MESSAGES_PER_REQUEST` | `128` | Number of `messages` entries |
| `CHAT_MAX_MESSAGE_CONTENT_BYTES` | `262144` | One message's string/text-part content |
| `CHAT_MAX_TEXT_PARTS_PER_MESSAGE` | `64` | Text parts in one message |
| `CHAT_MAX_VIDEOS_PER_REQUEST` | `1` | Inline video parts on explicitly enabled native Chat routes |
| `CHAT_MAX_VIDEO_DATA_URL_BYTES` | `10485760` | Encoded video data URL bytes; separate from frame/token limits |
| `CHAT_MAX_IMAGES_PER_REQUEST` | `8` | Image content parts in one request |
| `CHAT_MAX_IMAGES_PER_MESSAGE` | `4` | Image content parts in one message |
| `CHAT_MAX_IMAGE_URL_BYTES` | `4096` | One remote image URL |
| `CHAT_MAX_IMAGE_DATA_URL_BYTES` | `10485760` | One base64 image data URL |
| `CHAT_ALLOW_IMAGE_DATA_URLS` | `true` | Whether `data:image/...;base64,...` image URLs are accepted when route capability allows image input |
| `CHAT_ALLOW_REMOTE_IMAGE_URLS` | `true` | Whether `http`/`https` image URLs are accepted when route capability allows image input |
| `CHAT_MAX_FILES_PER_REQUEST` | `4` | Inline file content parts in one request |
| `CHAT_MAX_FILES_PER_MESSAGE` | `2` | Inline file content parts in one message |
| `CHAT_MAX_FILE_DATA_BYTES` | `10485760` | One `file.file_data` string, including any data-URL wrapper |
| `CHAT_MAX_FILE_NAME_BYTES` | `255` | One inline file `filename` |
| `CHAT_ALLOW_FILE_DATA_URLS` | `false` | Whether `data:<mime>;base64,...` file data URLs are accepted; raw base64 is accepted by default |
| `CHAT_ALLOW_FILE_IDS` | `false` | Reserved for a future Files API ownership policy; file IDs are rejected in this release |
| `CHAT_ALLOWED_FILE_MIME_TYPES` | `application/pdf,text/plain,text/markdown,text/csv,application/json` | Data-URL MIME allowlist for inline file inputs |
| `CHAT_ALLOWED_FILE_EXTENSIONS` | `.pdf,.txt,.md,.csv,.json` | Filename extension allowlist for inline file inputs |
| `CHAT_MAX_AUDIO_INPUTS_PER_REQUEST` | `4` | Audio input content parts in one request |
| `CHAT_MAX_AUDIO_INPUTS_PER_MESSAGE` | `2` | Audio input content parts in one message |
| `CHAT_MAX_AUDIO_INPUT_DATA_BYTES` | `10485760` | One `input_audio.data` base64 string |
| `CHAT_ALLOWED_AUDIO_INPUT_FORMATS` | `wav,mp3` | Allowed `input_audio.format` values |
| `CHAT_ALLOW_AUDIO_INPUT_DATA_URLS` | `false` | Must remain `false` for RC2; startup validation rejects `true` because Chat audio data URLs remain unsupported |
| `CHAT_ALLOWED_AUDIO_OUTPUT_FORMATS` | `wav,aac,mp3,flac,opus,pcm16` | Allowed non-streaming Chat Completions audio-output formats |
| `CHAT_ALLOWED_AUDIO_OUTPUT_VOICES` | `alloy,ash,ballad,coral,echo,fable,nova,onyx,sage,shimmer,marin,cedar` | Allowed built-in Chat Completions audio-output voices |
| `CHAT_ALLOW_CUSTOM_AUDIO_OUTPUT_VOICES` | `false` | Must remain `false` for RC2; startup validation rejects `true` because custom audio-output voices remain unsupported |
| `CHAT_ALLOW_STREAMING_AUDIO_OUTPUT` | `false` | Must remain `false` for RC2; startup validation rejects `true` because streaming audio output has no audio-aware live-burn/accounting support |
| `CHAT_ALLOW_AUDIO_OUTPUT_WITH_N_CHOICES` | `false` | Must remain `false` for RC2; startup validation rejects `true` because `n > 1` with Chat audio output is unsupported |
| `CHAT_MAX_TOOLS_PER_REQUEST` | `64` | `tools` entries |
| `CHAT_MAX_CUSTOM_TOOLS_PER_REQUEST` | `16` | Custom local tools in one request |
| `CHAT_MAX_FUNCTIONS_PER_REQUEST` | `64` | Legacy `functions` entries |
| `CHAT_MAX_SINGLE_TOOL_SCHEMA_BYTES` | `65536` | One function-tool or function-choice schema payload |
| `CHAT_MAX_TOTAL_TOOL_SCHEMA_BYTES` | `262144` | Total local function-tool schema payloads |
| `CHAT_MAX_CUSTOM_TOOL_FORMAT_BYTES` | `65536` | One serialized custom-tool `format` object |
| `CHAT_MAX_CUSTOM_TOOL_GRAMMAR_BYTES` | `32768` | One raw custom-tool grammar definition |
| `CHAT_MAX_RESPONSE_FORMAT_SCHEMA_BYTES` | `65536` | `response_format.json_schema` |
| `CHAT_MAX_METADATA_BYTES` | `16384` | Serialized `metadata` object |
| `CHAT_MAX_METADATA_KEYS` | `32` | `metadata` key count |
| `CHAT_MAX_METADATA_KEY_BYTES` | `128` | One metadata key |
| `CHAT_MAX_STOP_SEQUENCES` | `4` | Stop sequence count |
| `CHAT_MAX_STOP_SEQUENCE_BYTES` | `1024` | One stop sequence |
| `CHAT_MAX_USER_FIELD_BYTES` | `1024` | `user` field |
| `CHAT_MAX_PREDICTION_BYTES` | `65536` | Serialized `prediction` object |
| `CHAT_MAX_STREAM_OPTIONS_BYTES` | `8192` | Serialized `stream_options` object |
| `CHAT_MAX_LOGIT_BIAS_BYTES` | `16384` | Serialized `logit_bias` object |
| `CHAT_MAX_TOOL_NAME_BYTES` | `128` | Function tool/choice name |
| `CHAT_MAX_TOOL_DESCRIPTION_BYTES` | `4096` | Function description |
| `CHAT_MAX_CUSTOM_TOOL_NAME_BYTES` | `128` | Custom tool/choice name |
| `CHAT_MAX_CUSTOM_TOOL_DESCRIPTION_BYTES` | `4096` | Custom tool description |

Image input to text output is enabled only when the resolved route explicitly
sets `chat_image_inputs=true`. Inline file input to text output is enabled only
when the route sets `chat_file_inputs=true`. Audio input to text output is
enabled only when the route sets `chat_audio_inputs=true`. Non-streaming audio
output is enabled only when the route sets `chat_audio_outputs=true` and the
active pricing row provides `pricing_metadata.audio_output_price_per_1m`. RC2
supports raw base64 `wav`/`mp3` audio input and non-streaming audio output in
`wav`, `aac`, `mp3`, `flac`, `opus`, or `pcm16` with built-in voice names only.
The
image/file/audio caps above bound request shape before provider forwarding.
SLAIF does not fetch remote image URLs, fetch file or audio URLs, upload files
upstream, transcribe audio locally, transcode audio, decode media payloads,
store/log image, file, audio, transcript, request, or response payloads, or
infer final image/file/audio billing from URL/base64 byte size, transcript
length, audio format, voice, or duration; final accounting continues to use
provider usage/cost. File IDs, file URLs, audio URLs, audio data URLs, streaming
audio output, custom audio-output voices, previous-audio references, and `n > 1`
with audio output remain unsupported.

Standalone Audio API support is separate from Chat request-body audio. Current
RC2 support implements bounded `POST /v1/audio/speech`,
`POST /v1/audio/transcriptions`, and `POST /v1/audio/translations` behind
separate endpoint permissions plus explicit route/model `audio_endpoints`
capability flags.

| Setting | Default | Applies to |
| --- | ---: | --- |
| `AUDIO_SPEECH_ALLOWED_MODELS` | `tts-1,tts-1-hd,gpt-4o-mini-tts,gpt-4o-mini-tts-2025-12-15` | Resolved standalone speech route models |
| `AUDIO_SPEECH_ALLOWED_RESPONSE_FORMATS` | `mp3,opus,aac,flac,wav,pcm` | Standalone speech `response_format` values |
| `AUDIO_SPEECH_ALLOWED_VOICES` | `alloy,ash,ballad,coral,echo,fable,nova,onyx,sage,shimmer,verse,marin,cedar` | Built-in standalone speech voices |
| `AUDIO_SPEECH_MAX_INPUT_CHARS` | `4096` | Standalone speech `input` text length |
| `AUDIO_SPEECH_MAX_INSTRUCTIONS_BYTES` | `8192` | Standalone speech `instructions` bytes |
| `AUDIO_TRANSCRIPTION_ALLOWED_MODELS` | `gpt-4o-transcribe,gpt-4o-mini-transcribe,gpt-4o-mini-transcribe-2025-12-15,whisper-1,gpt-4o-transcribe-diarize` | Resolved standalone transcription route models |
| `AUDIO_TRANSLATION_ALLOWED_MODELS` | `whisper-1` | Resolved standalone translation route models |
| `AUDIO_UPLOAD_MAX_FILE_BYTES` | `26214400` | One uploaded standalone transcription/translation file |
| `AUDIO_UPLOAD_ALLOWED_EXTENSIONS` | `.flac,.mp3,.mp4,.mpeg,.mpga,.m4a,.ogg,.wav,.webm` | Standalone transcription/translation filename extension allowlist |
| `AUDIO_UPLOAD_ALLOWED_MIME_TYPES` | `audio/flac,audio/m4a,audio/mp3,audio/mp4,audio/mpeg,audio/mpga,audio/ogg,audio/wav,audio/webm,application/octet-stream,video/mp4` | Standalone transcription/translation MIME allowlist |
| `AUDIO_UPLOAD_MAX_FILENAME_BYTES` | `255` | One uploaded filename |
| `AUDIO_TRANSCRIPTION_ALLOWED_RESPONSE_FORMATS` | `json,text,srt,verbose_json,vtt` | Standalone transcription `response_format` values |
| `AUDIO_TRANSLATION_ALLOWED_RESPONSE_FORMATS` | `json,text,srt,verbose_json,vtt` | Standalone translation `response_format` values |
| `AUDIO_TRANSCRIPTION_ALLOWED_INCLUDE_VALUES` | `logprobs` | Standalone transcription `include` allowlist |
| `AUDIO_ALLOWED_TIMESTAMP_GRANULARITIES` | `word,segment` | Standalone transcription `timestamp_granularities` allowlist |
| `AUDIO_TRANSCRIPTION_MAX_PROMPT_BYTES` | `8192` | Standalone transcription `prompt` bytes |
| `AUDIO_TRANSLATION_MAX_PROMPT_BYTES` | `8192` | Standalone translation `prompt` bytes |

Standalone speech accepts only validated JSON fields `model`, `input`, `voice`,
`response_format`, `speed`, and `instructions`. Standalone transcription and
translation accept only validated multipart uploads plus the explicitly allowed
text fields documented above. URLs, provider file IDs, custom voices,
`/v1/audio/voices`, `/v1/files`, and raw payload passthrough remain
unsupported. Realtime support is separate and limited to the bounded
`POST /v1/realtime/client_secrets` slice documented below. Uploaded audio
bytes, generated speech bytes, transcripts, prompt text, and raw
multipart/JSON bodies are not stored or logged.

Standalone embeddings support is separate again. Current RC2 support implements
bounded `POST /v1/embeddings` behind its own endpoint permission plus explicit
route/model `embeddings` capability flags.

| Setting | Default | Applies to |
| --- | ---: | --- |
| `EMBEDDINGS_MAX_INPUT_ITEMS` | `128` | Maximum number of top-level embedding inputs |
| `EMBEDDINGS_MAX_TEXT_ITEM_BYTES` | `262144` | Maximum UTF-8 bytes for one text input item |
| `EMBEDDINGS_MAX_TOTAL_INPUT_BYTES` | `1048576` | Maximum total UTF-8/serialized input bytes |
| `EMBEDDINGS_MAX_TOKEN_ARRAY_LENGTH` | `32768` | Maximum token count in one token-array item |
| `EMBEDDINGS_MAX_TOTAL_ESTIMATED_TOKENS` | `262144` | Maximum conservative total estimated input tokens |
| `EMBEDDINGS_MAX_DIMENSIONS` | `3072` | Maximum requested dimensions when route capability allows them |
| `EMBEDDINGS_MAX_USER_BYTES` | `1024` | Maximum UTF-8 bytes for the optional `user` field |

Standalone embeddings accepts only validated JSON fields `model`, `input`,
`encoding_format`, `dimensions`, and `user`. Supported `encoding_format`
values are `float` and `base64`. Supported `input` shapes are a non-empty
string, a non-empty array of strings, a non-empty array of integer tokens, or a
non-empty array of token arrays. Empty strings, empty arrays, mixed arrays,
nested non-token arrays, unknown fields, unsupported encoding formats, and
dimensions/user values outside the configured bounds are rejected before route
resolution, pricing, quota reservation, or provider forwarding. Input strings,
token arrays, embedding vectors, and raw request/response bodies are not stored
or logged.

Realtime client-secret support is separate again. Current RC2 support
implements bounded `POST /v1/realtime/client_secrets` only for the browser/mobile
WebRTC admission flow. It requires its own endpoint permission plus explicit
route/model `realtime.audio=true` and `realtime.webrtc_client_secrets=true`
capability flags. OpenAI's current Realtime docs/SDK describe client secrets as
reusable until expiry and later session behavior as client-updatable, so SLAIF
does not treat issuance as a hard actual-usage bound. Quota-limited keys fail
closed unless the route also sets
`realtime.client_secret_direct_provider_exposure_accepted=true` and the pricing
row has a non-refundable `request_price` admission charge.

| Setting | Default | Applies to |
| --- | ---: | --- |
| `REALTIME_ALLOWED_AUDIO_FORMAT_TYPES` | `audio/pcm,audio/pcmu,audio/pcma` | Allowed GA Realtime audio format `type` values for `session.audio.input.format` and `session.audio.output.format` |
| `REALTIME_ALLOWED_VOICES` | `alloy,ash,ballad,coral,echo,sage,shimmer,verse,marin,cedar` | Allowed built-in Realtime output voices |
| `REALTIME_PCM_AUDIO_RATE` | `24000` | Required PCM sample rate when format `type` is `audio/pcm` |
| `REALTIME_CLIENT_SECRET_MIN_TTL_SECONDS` | `10` | Minimum allowed `expires_after.seconds` |
| `REALTIME_CLIENT_SECRET_DEFAULT_TTL_SECONDS` | `600` | Injected default TTL when `expires_after` is omitted |
| `REALTIME_CLIENT_SECRET_MAX_TTL_SECONDS` | `7200` | Maximum allowed `expires_after.seconds` |
| `REALTIME_MAX_INSTRUCTIONS_BYTES` | `8192` | Maximum UTF-8 bytes for bounded `session.instructions` |
| `REALTIME_DEFAULT_MAX_OUTPUT_TOKENS` | `1024` | Injected default `session.max_output_tokens` when omitted |
| `REALTIME_MAX_OUTPUT_TOKENS` | `4096` | Maximum allowed `session.max_output_tokens` |

Realtime client-secret requests accept only validated top-level
`expires_after` and `session` fields. The current safe subset supports only
`session.type="realtime"`, `session.output_modalities=["audio"]`, bounded
`session.instructions`, bounded integer `session.max_output_tokens`, optional
`session.audio.input.format`, required `session.audio.output.format`, and a
built-in string `session.audio.output.voice`. `expires_after.anchor` must be
`created_at`, and `expires_after.seconds` must remain within the configured
TTL bounds. Unknown fields, transcription sessions, translation, tools,
`tool_choice`, MCP/connectors, tracing, prompt templates, arbitrary metadata,
URLs, file IDs, custom voices, unsupported audio formats, and `"inf"`
`max_output_tokens` are rejected before route resolution, pricing, quota
reservation, or provider forwarding. `/v1/realtime/calls`, server-side
WebSocket proxying, SIP, and Realtime tools remain deferred. Ephemeral client
secrets, instructions text, audio payloads, transcripts, raw session config,
raw SDP, and raw event bodies are not stored or logged.

Scalar Chat Completions controls are validated explicitly: `temperature`
must be between `0` and `2`, `top_p` between `0` and `1`, presence/frequency
penalties between `-2` and `2`, `top_logprobs` between `0` and `20` and only
with `logprobs=true`, `logit_bias` values between `-100` and `100`,
`reasoning_effort` one of `minimal`, `low`, `medium`, or `high`, `service_tier`
omitted or `auto`, and `n` a positive integer up to
`CHAT_MAX_CHOICES_PER_REQUEST`. `n > 1` also requires the resolved route to set
`chat_multiple_choices=true`. Output-token caps remain per choice; quota and
cost reservation multiply possible output by `n`, while input estimation is not
multiplied.

## Trusted Calibration Keys

Trusted calibration keys are real gateway keys for trusted organizers/admins.
They are short-lived, request-limited, and use normal authentication, routing,
provider-secret isolation, PostgreSQL accounting, usage ledger, usage
profiling, and audit behavior. Their discovery policy may pass routed Chat
Completions hosted-capability markers only when the resolved route metadata
explicitly allows that capability, so an admin can later derive strict
participant policies/templates from observed usage. They are not participant
keys and do not enable `/v1/responses` or `/v1/completions`.

- `CALIBRATION_KEYS_ENABLED` defaults to `true` for development/test
  convenience. Operators should treat production calibration keys as privileged
  and issue them only to trusted organizers.
- `TRUSTED_CALIBRATION_MAX_REQUESTS` defaults to `10` and bounds the required
  `request_limit_total` for trusted calibration key creation.
- `TRUSTED_CALIBRATION_MAX_VALID_DAYS` defaults to `7`.
- `TRUSTED_CALIBRATION_ALLOW_UNKNOWN_HOSTED_TOOLS` defaults to `true` so
  discovery can observe provider-side tool type names. Normal keys still reject
  unknown tool types.
- `TRUSTED_CALIBRATION_ALLOW_EXTERNAL_AUTHORITY` defaults to `false`.
  External MCP/connectors, provider-side authorization fields, connector IDs,
  server URLs, and approval flows remain denied by default.

CLI creation requires `--trusted-calibration`,
`--confirm-trusted-calibration`, a non-empty `--reason`, a small
`--request-limit-total`, and a short validity window. The admin key creation
page exposes the same trusted-calibration mode with an explicit warning and
confirmation checkbox, then calls the same key service. Bulk key import does not
create trusted calibration keys.

Admins can summarize observed trusted-calibration usage with
`slaif-gateway calibration summarize` or from the trusted key detail page. That
preview uses a source key, optional time window, and multiplier to propose
strict participant policy values. Preview is read-only: no templates,
participant keys, key policy changes, routes, or pricing rows are created or
updated. After review, admins can create a durable key template from the
proposal with `slaif-gateway templates create-from-calibration` or the
dashboard. That writes only template/revision rows and safe audit metadata; it
does not create participant keys or mutate existing gateway keys. Admins can
then create exactly one normal key from a selected immutable revision with
`slaif-gateway keys create-from-template` or the template detail page. Bulk
template-based participant key creation remains future work.

The GUI calibration preview additionally offers a bounded, no-store JSON
download of that same typed summary/proposal (the CLI-compatible projection
with exact machine units). The download re-validates the same
trusted-calibration key/time/multiplier/auth/CSRF gates and input validation
at download time, is recomputed from the CURRENT data for the same chosen
inputs (not a frozen earlier result), rotates no displayed form token, and
writes nothing to disk, logs, or audit. The export boundary is fail-closed:
the WHOLE artifact is refused (fixed safe 400, no echo of the refused
value, unchanged CLI-compatible shape) when ANY nested canonical string is
a known incoming authentication alias or recognized complete credential
material, and oversize output is refused at the finite 1 MiB local output
ceiling (explicit refusal, never truncation). Success and refusal responses
- including the malformed-key early 404 - are private no-store/no-cache and
nosniff.

## Responses API Configuration

The current Responses API foundation is text-output only. It supports
string input or bounded input item arrays, route-enabled user-message
`input_image` URL/data URL parts for image input to text output,
route-enabled user-message `input_file` URL/data URL parts for file input to
text output, non-streaming JSON, typed SSE text streaming, and non-streaming
structured `text.format` JSON object/schema output when route capability
metadata allows it. It also supports non-streaming local/client-side function
tools when route capability metadata allows them, and non-streaming
local/client-side custom tools when route capability metadata allows them.
Non-streaming stored create, non-streaming `previous_response_id`, input-item
listing, non-streaming `conversation` use in `POST /v1/responses`, and
Conversation item resource proxying are
available only when route capability metadata allows them and local ownership
checks pass. `POST /v1/conversations`, `GET /v1/conversations/{id}`, and
`DELETE /v1/conversations/{id}` are metadata/control proxy calls that require
explicit endpoint permission and safe local conversation-reference metadata;
they do not reserve generation quota or create normal generation usage ledger
rows. `POST`/`GET`/`DELETE /v1/conversations/{id}/items` are also explicit
endpoint-permission resource proxy calls, limited to validated safe payloads
and safe local conversation-reference ownership. `POST /v1/responses/compact`
is a separate bounded non-streaming
text-focused endpoint with explicit
`/v1/responses/compact` endpoint permission, route capability, pricing, and
provider usage finalization. Ordinary create reuses
`DEFAULT_MAX_OUTPUT_TOKENS` and `HARD_MAX_OUTPUT_TOKENS` for
`max_output_tokens`, and adds bounded request-shape caps:

- `RESPONSES_MAX_INPUT_TEXT_BYTES=262144`
- `RESPONSES_MAX_INPUT_ITEMS=128` (packaged default; the local Codex deployment
  overrides this with `65536`, see the
  [input-item ceiling runbook](runbooks/codex-input-item-count.md))
- `RESPONSES_MAX_INPUT_ITEM_TEXT_BYTES=262144`
- `RESPONSES_MAX_TOTAL_INPUT_TEXT_BYTES=1048576`
- `RESPONSES_MAX_TEXT_CONTENT_PARTS_PER_ITEM=64`
- `RESPONSES_MAX_INSTRUCTIONS_BYTES=65536`
- `RESPONSES_MAX_METADATA_BYTES=16384`
- `RESPONSES_MAX_METADATA_KEYS=32`
- `RESPONSES_MAX_STREAM_OPTIONS_BYTES=8192`
- `RESPONSES_MAX_TEXT_FORMAT_BYTES=65536`
- `RESPONSES_MAX_JSON_SCHEMA_BYTES=65536`
- `RESPONSES_MAX_TEXT_FORMAT_NAME_BYTES=64`
- `RESPONSES_MAX_TEXT_FORMAT_DESCRIPTION_BYTES=4096`
- `RESPONSES_MAX_TOOLS_PER_REQUEST=64`
- `RESPONSES_MAX_FUNCTION_TOOLS_PER_REQUEST=64`
- `RESPONSES_MAX_CUSTOM_TOOLS_PER_REQUEST=64`
- `RESPONSES_MAX_FUNCTION_TOOL_NAME_BYTES=128`
- `RESPONSES_MAX_FUNCTION_TOOL_DESCRIPTION_BYTES=4096`
- `RESPONSES_MAX_SINGLE_FUNCTION_TOOL_SCHEMA_BYTES=65536`
- `RESPONSES_MAX_TOTAL_FUNCTION_TOOL_SCHEMA_BYTES=262144`
- `RESPONSES_MAX_FUNCTION_CALL_OUTPUT_BYTES=262144`
- `RESPONSES_MAX_CUSTOM_TOOL_NAME_BYTES=128`
- `RESPONSES_MAX_CUSTOM_TOOL_DESCRIPTION_BYTES=4096`
- `RESPONSES_MAX_CUSTOM_TOOL_FORMAT_DEFINITION_BYTES=65536`
- `RESPONSES_MAX_TOTAL_CUSTOM_TOOL_FORMAT_BYTES=262144`
- `RESPONSES_MAX_CUSTOM_TOOL_CALL_OUTPUT_BYTES=262144`
- `RESPONSES_MAX_IMAGE_PARTS_PER_REQUEST=0` (default: no gateway image-count cap;
  the upstream model decides how many images it accepts. A positive value is
  an explicit operator cap; negative values are invalid. Per-image/aggregate
  byte limits and token/context accounting remain independent.)
- `RESPONSES_MAX_IMAGE_URL_BYTES=4096`
- `RESPONSES_MAX_IMAGE_DATA_URL_BYTES=20971520`
- `RESPONSES_MAX_TOTAL_IMAGE_DATA_URL_BYTES=41943040` (40 MiB packaged default;
  the [Codex image-history runbook](runbooks/codex-image-payload-size.md) shows
  the explicit 128 MiB deployment override and rolling API reload)
- `RESPONSES_ALLOWED_IMAGE_MIME_TYPES=image/png,image/jpeg,image/webp,image/gif`
- `RESPONSES_MAX_FILE_PARTS_PER_REQUEST=8`
- `RESPONSES_MAX_FILE_URL_BYTES=4096`
- `RESPONSES_MAX_FILE_DATA_URL_BYTES=26214400`
- `RESPONSES_MAX_TOTAL_FILE_DATA_URL_BYTES=52428800`
- `RESPONSES_MAX_FILE_NAME_BYTES=255`
- `RESPONSES_MAX_PREVIOUS_RESPONSE_ID_BYTES=256`
- `RESPONSES_MAX_CONVERSATION_ID_BYTES=256`
- `RESPONSES_ALLOWED_FILE_MIME_TYPES=application/pdf,text/plain,text/markdown,text/csv,application/json,text/html,text/xml,application/xml`
- `RESPONSES_ALLOWED_FILE_EXTENSIONS=.pdf,.txt,.md,.csv,.json,.html,.xml`
- `RESPONSES_COMPACT_DEFAULT_MAX_OUTPUT_TOKENS=12000`
- `RESPONSES_COMPACT_HARD_MAX_OUTPUT_TOKENS=24000`

These are validation caps, not feature toggles. Responses still requires a key
with `/v1/responses` in its endpoint policy, a resolved route with explicit
Responses text/stateless capability metadata, and an active `/v1/responses`
pricing row.

Responses compact settings control admission-time output reservation for
`POST /v1/responses/compact`. They are not feature toggles and do not enable
compact without explicit key permission, a `/v1/responses/compact` route and
pricing row, and `capabilities.responses.compact=true`. Compact input/output
and encrypted compaction content remain outside logs and durable metadata.

Ordinary Responses keeps `DEFAULT_MAX_OUTPUT_TOKENS=1024`. A request with all
four prior Codex gates instead requires strict route `codex_limits` and replaces
only the injected ordinary default with
`codex_limits.default_max_output_tokens` (32,768 in the qualification profile).
Optional route `codex_context_admission` selects `gateway_estimate` (omitted
by default) or `upstream`. The latter delegates actual context validation to a
qualified clipping backend; it keeps capped forwarding, conservative quota/TPM/
cost reservation and absolute operator input/output limits. This is database
route configuration, not an environment variable or client/key setting. See the
[Qwen configuration example](codex-tuning-qwen.md#context-admission-for-a-clipping-backend).
The result remains bounded by the route maximum, route context window, and the
operator ceilings above. The qualification 1,050,000/128,000 values are
configured model data, not universal provider facts or unlimited output.

Codex V1 compact is a separate default-off slice. The key and route must enable
`codex_request_envelope`, `codex_client_tools`,
`codex_streaming_tool_events`, `codex_encrypted_reasoning_replay`, and
`codex_compaction`; the route must also supply strict `codex_limits`. An
explicit `codex_compaction_compatible_route_ids` list may permit a different
ordinary/compact route row only for the same provider and upstream model. V2
`compaction_trigger` must remain disabled in the SLAIF Codex profile.

### Codex protocol qualification and profile v2

The Qwen3.8-27B text / Codex 0.148 candidate is currently
`mocked-conformant, unregistered, live target absent`. Its candidate metadata
uses Responses text only, a 150,000-token context window, client-local
compaction at 125,000 tokens, and conservative 8,192/24,576 default/max output
limits. It is not available to production route declarations, CLI/admin
selection, or live qualification until the bounded private-vLLM phase succeeds.

`slaif-gateway codex inspect` reads provider, route, active pricing, and FX
state and reports deterministic safe qualification fields only. A positive
`protocol_qualified` result requires the exact enabled
`gpt-5.6-sol` `/v1/responses` and `/v1/responses/compact` pair, reciprocal
compatible UUIDs, the five Codex route gates, strict limits, exact pinned
qualification metadata, an enabled provider, and complete active pricing plus
FX where required. Each exact nested Responses map must also be accepted by the
normal runtime parser: `text=true` and strict known boolean flags are baseline,
ordinary Responses additionally requires stateless streaming and route
streaming, and compact requires its compact flag. Each row must be selected by
normal provider-constrained runtime ranking. Missing metadata is
`not_declared`; malformed or stale state fails closed. This command does not
call providers or mutate catalog state.

After exactly one ready Responses route is present, generate the credential-free
profile artifacts with:

```bash
slaif-gateway codex profile \
  --base-url https://api.ulfe.slaif.si/v1
```

Merge the printed `[model_providers.slaif]` fragment into
`$CODEX_HOME/config.toml`. Put the separately printed complete profile content,
whose top-level keys are `model="gpt-5.6-sol"` and
`model_provider="slaif"` plus `[features] remote_compaction_v2=false`, in
`$CODEX_HOME/slaif.config.toml`. Set the gateway-issued key only through
`OPENAI_API_KEY`, then run `codex --profile slaif`. The JSON form uses
`--json`. Neither form accepts a key, writes either file, emits a user-specific
home path, or installs a replacement model catalog. Legacy `profile =
"slaif"`/`[profiles.slaif]` layouts are invalid for this named profile-v2
workflow.

The admin model selector displays the same parsed qualification badge and safe
reason codes. Its explicit Codex protocol-pilot checkbox does not relax policy:
confirmation, a standard key, exactly one ready provider/model, exact endpoints
`/v1/models`, `/v1/responses`, and `/v1/responses/compact`, positive finite
request/token/EUR cost limits, and an audit reason are all required before
mutation. It sets only the five canonical Codex Responses capabilities and
local `function`/`custom` tool types through the normal key service. Direct
plaintext-once and email-delivery creation results show only those fixed names
when the policy exists; email delivery still suppresses plaintext and ordinary
no-policy results omit the summary. The objective-011 local phase gate
additionally qualifies the exact pinned profile through a real local gateway
with disposable PostgreSQL, private Redis, and a numeric-loopback provider
mock. A bounded real-OpenAI pilot is prepared but was not run;
`real_provider_e2e=false` remains authoritative.

The isolated profile verifier owns its ephemeral numeric-loopback endpoint and
has exactly one supported invocation:

```bash
.venv/bin/python scripts/verify_codex_profile.py
```

It accepts no options or positional arguments and rejects extras without
reflecting their contents. An operator-supplied gateway URL is never accepted
by this verifier.

The distinct unified local gateway verifier is manual and requires an
explicitly disposable `TEST_DATABASE_URL` on `127.0.0.1`. It refuses ambient
`DATABASE_URL` and all real-provider variables. The URL must use exactly
`postgresql+asyncpg`, an explicit simple user, explicit numeric-loopback TCP
port, and one test/dev/local database name. Every query string (including
socket/host/port/options overrides), fragment, implicit port, alternate scheme,
and whitespace/control form is rejected. The verifier starts its own loopback
gateway/mock and private no-persistence Redis and emits fixed facts only:

```bash
unset DATABASE_URL OPENAI_API_KEY OPENAI_UPSTREAM_API_KEY OPENROUTER_API_KEY
unset RUN_UPSTREAM_TESTS
TEST_DATABASE_URL='postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/DISPOSABLE_TEST_DB' \
  .venv/bin/python scripts/verify_codex_gateway_e2e.py
```

The URL values shown are non-secret placeholders. Supply the actual dummy DSN
privately without printing it or retaining it in shell history. The database
must be created empty and dropped by the operator as an exact validated target.
This command is not a real-provider switch and must not be placed in pytest,
CI, startup, packaging, Docker, or HPC automation. The later human-only
provider procedure is
[`runbooks/codex-openai-pilot.md`](runbooks/codex-openai-pilot.md).

Responses custom-tool settings cap local/client-side custom tool names,
descriptions, grammar definitions, total custom format bytes, and string-only
`custom_tool_call_output` follow-up input. They do not enable hosted tools,
MCP/connectors, provider-side storage, tool execution, multimodal tool
outputs, or streaming custom tools.

Responses image settings cap user-message `input_image.image_url` values.
Remote `http`/`https` URLs are forwarded only after shape/credential/fragment
validation; image data URLs are MIME/base64 checked and capped. They do not
enable `input_image.file_id`, `/v1/files`, audio input/output, image
generation, hosted tools, stateful Responses, or server-side URL fetching.

Responses file settings cap user-message `input_file.file_url`,
`filename`, and `file_data` values. File URLs must be fully qualified HTTPS
URLs without embedded credentials or fragments and with allowed extensions.
Inline file data must use configured base64 data URL MIME types and a safe
basename filename. These settings do not enable `input_file.file_id`,
provider-side file upload/lifecycle, file search/retrieval tools, server-side
fetching, parsing, OCR, indexing, audio input/output, or Office/spreadsheet
formats outside the configured allowlist.

### Codex 0.162 file-backed compatibility profile

`CODEX_COMPATIBILITY_PROFILE_FILE` is an operator-only override for the
Codex 0.162 data-revision compatibility profile. Empty (the default) uses
the packaged default profile DATA shipped inside the installed package
(`slaif_gateway/modules/clients/profiles/codex_0162.json`, revision 8,
canonical digest `1d1e5b05587d1a8bf1f90057e43e357b7b3627dc3268ec09108e5fafa52e6d11`).

A configured path must name a bounded regular UTF-8 JSON file describing
data revision >= 3, schema version 1, the finite namespace/prefix/grammar
traits, ceilings not above the installed hard caps, and exact provenance.
The file is read once at process bootstrap (HTTP app factory and the CLI
commands that need the active profile); a missing, malformed, duplicate-key,
nonfinite, unknown-field, above-cap, or unsafe-grammar file fails closed
with a fixed safe error — no silent fallback to the packaged default.
Client request metadata, headers, model names, and user agents cannot
select a profile file. There is no hot reload: running processes keep their
bootstrap snapshot until restart/drain, so operators validate a candidate
with `slaif-gateway codex inspect-profile-file`, deploy it, restart all
workers, verify `show-profile` matches the HTTP snapshot, and then migrate
pinned keys with `slaif-gateway codex migrate-key-profile`. A profile can
describe namespace names, prefixes, grammar traits, and ceilings only; it
cannot grant permissions, endpoints, providers, hosted authority, or
executable behavior.

## External-tool policy configuration

Objective 012 defines the `strict_bounded` / `external_tool_fenced` contract
and immutable absolute maxima. Objective 013 adds four positive installation
settings, each defaulting to and never exceeding its contract maximum:

```text
EXTERNAL_TOOL_MAX_DISTINCT_CAPABILITIES=16
EXTERNAL_TOOL_MAX_APPROVED_DESTINATIONS=8
EXTERNAL_TOOL_MAX_PROVIDER_TOOL_DECLARATIONS_PER_REQUEST=16
EXTERNAL_TOOL_MAX_PROVIDER_TOOL_CALLS_PER_REQUEST=16
```

They bound validation of persisted key/template/route policy. They are not
global enable switches: runtime also requires the exact request, key, route,
provider, pricing, and quota contract. The sole implemented hosted path is
OpenAI Responses canonical `web_search` with matching `provider_web_search`
fenced policy. Remote MCP/connectors, provider URL fetch, unknown authority, and
every other hosted family remain denied.

The fence and full-remaining-balance reservation use the locked key row; these
settings remain ceilings rather than standalone authorization. The bounded
web-search runtime also requires the hold/reconciliation and selected provider
contract documented in the compatibility and accounting contracts.
Local function/custom and
gated Codex client-tool request caps
listed above remain active independent controls; they do not enable hosted
tools, MCP/connectors, web/file search, code interpreter, hosted shell, computer
use, image generation, tool search, skills, storage, provider authentication,
or background mode. The fenced web-search mode also requires the exact exclusive-
key fence, single-request-overrun acknowledgement, following-request block, and
missing/ambiguous-cost hold contract documented in
[`accounting.md`](accounting.md).

Possible future Responses setting names:

- `ENABLE_RESPONSES_API=false`
- `RESPONSES_DEFAULT_ENABLED_FOR_KEYS=false`
- `RESPONSES_MAX_TOOL_CALLS_DEFAULT`
- `RESPONSES_ALLOWED_TOOLS_DEFAULT`
- `RESPONSES_MAX_SINGLE_REQUEST_COST_EUR_DEFAULT`
- `PRICING_CATALOG_FETCH_ENABLED=false`
- `OPENROUTER_PRICE_REFRESH_ENABLED=false`

The intended behavior is documented in
[`responses-compatibility.md`](responses-compatibility.md),
[`key-templates.md`](key-templates.md), and
[`pricing-catalog.md`](pricing-catalog.md). Unimplemented settings are not added
to `.env.example` so operators do not mistake roadmap names for active runtime
controls.

## Metrics, Readiness, And Logging

- `/healthz` is process liveness and can be public-ish.
- `/readyz` checks database/schema readiness and Redis readiness only when
  Redis-backed features are enabled. In production it also checks enabled
  provider config rows for present `api_key_env_var` names and returns
  `provider_secrets=missing` with HTTP 503 when any referenced env var is absent.
  Keep it internal or allowlisted in production.
- `/metrics` exposes Prometheus metrics. Keep it internal or allowlisted in
  production.
- `ENABLE_METRICS=false` disables metrics.
- `METRICS_REQUIRE_AUTH`, `METRICS_PUBLIC_IN_PRODUCTION`, and
  `METRICS_ALLOWED_IPS` control production metrics exposure.
- `READYZ_INCLUDE_DETAILS` controls whether exact readiness details such as
  Alembic revisions and missing provider-secret env var names are included.
- `REQUEST_ID_HEADER`, `LOG_LEVEL`, and `STRUCTURED_LOGS` control request IDs
  and application logging output. Application settings default to `INFO` and
  structured JSON, while the checked-in local Docker `.env.example` overrides
  them to DEBUG and readable console logs for first-time diagnosis.
- `GUNICORN_LOG_LEVEL` and `CELERY_LOG_LEVEL` are Docker/Compose process-level
  controls for the API process manager and Celery worker/scheduler. They are
  intentionally shell/Compose settings rather than application `Settings`
  fields.

Production startup logs warn when risky explicit overrides make `/metrics`
public or `/readyz` more detailed than the safe default. These warnings are not a
substitute for internal networking, reverse proxy allowlists, or an admin/auth
layer.

Structured logs redact gateway keys, provider keys, passwords, cookies, session
tokens, token hashes, encrypted payloads, nonces, and other sensitive fields.
Admin failure pages show a safe diagnostic/reference ID, but never stack traces
or raw exception text. Operators can search server logs for that ID.

For local diagnostics, prefer:

```bash
LOG_LEVEL=DEBUG
STRUCTURED_LOGS=false
GUNICORN_LOG_LEVEL=debug
CELERY_LOG_LEVEL=DEBUG
```

Inspect logs with:

```bash
docker compose logs -f api
docker compose logs -f worker scheduler
docker compose logs api | rg '<diagnostic-id>'
```

Logs remain redacted, but they are still operator-side operational records and
must not be treated as a secret store or exposed through the dashboard.

## CLI Diagnostics

`LOG_LEVEL` is the persistent application logging switch for web/API, worker,
scheduler, and CLI processes that read the environment. For one-off CLI
diagnostics, use the global CLI options instead of editing `.env`:

```bash
slaif-gateway --verbose version
slaif-gateway --log-level DEBUG keys list
```

`--verbose` is equivalent to a per-command CLI `LOG_LEVEL=DEBUG` override.
`--log-level` accepts `DEBUG`, `INFO`, `WARNING`, `ERROR`, and `CRITICAL`.
Supplying both options is rejected to avoid ambiguous diagnostics. CLI
diagnostic logs use the same redaction pipeline as the web app and are written
to stderr, so JSON command output on stdout remains machine-readable.

CLI verbosity does not change running web/API, Gunicorn, worker, or scheduler
processes. To diagnose admin pages or `/v1` requests, set `LOG_LEVEL` for the
API process and use the Docker/Compose process-level controls described above.

## Admin Web

- `ENABLE_ADMIN_DASHBOARD` enables the server-rendered admin web foundation.
- `SLAIF_BRANDING_DIR` (optional, default blank) points at the read-only
  operator branding directory; unset or blank disables overrides and the
  packaged identity is used. See [Operator branding](branding.md) for
  slots, formats, the compose overlay, refresh, and fallback behavior.
- `ADMIN_SESSION_SECRET` signs/HMACs admin session and CSRF tokens.
- `ADMIN_SESSION_COOKIE_NAME` controls the browser session cookie name.
- `ADMIN_SESSION_COOKIE_SECURE` can override cookie `Secure`; when unset it is
  enabled in production and disabled in development/test.
- `ADMIN_SESSION_COOKIE_HTTPONLY` defaults to true.
- `ADMIN_SESSION_COOKIE_SAMESITE` defaults to `lax`.
- `ADMIN_SESSION_TTL_SECONDS` controls server-side admin session lifetime.
- `ADMIN_LOGIN_CSRF_COOKIE_NAME` controls the temporary login CSRF cookie name.
- `ADMIN_CSRF_TTL_SECONDS` controls login CSRF token lifetime.
- `ADMIN_LOGIN_RATE_LIMIT_ENABLED` controls DB/audit-backed failed-attempt
  lockout for `/admin/login`.
- `ADMIN_LOGIN_MAX_FAILED_ATTEMPTS` defaults to `5`.
- `ADMIN_LOGIN_WINDOW_SECONDS` defaults to `900`.
- `ADMIN_LOGIN_LOCKOUT_SECONDS` defaults to `900`.

The current web surface includes `/admin/login`, `/admin/logout`, a placeholder
`/admin` dashboard, key list/detail pages under `/admin/keys`, owner,
institution, and cohort list/detail/create/edit pages, provider config list/detail/create/edit
pages under `/admin/providers`, model route list/detail/create/edit pages under
`/admin/routes`, pricing list/detail/create/edit pages under `/admin/pricing`,
FX list/detail/create/edit pages under `/admin/fx`, and read-only usage, audit,
and email delivery list/detail pages. The key pages
show safe metadata only: public key ID, prefix, hint, owner, status, validity,
quota counters, policy summaries, and rate-limit policy. `/admin/keys/create`
creates one key for an existing owner/cohort. Key creation and validity-edit
forms use UTC date/time pickers; key creation accepts either Valid
until or positive Valid days, with blank Valid from meaning now. For selected
ready Qwen 0.162 Codex routes, the key-creation form offers a separate
confirmed Codex option that pins the active module and grants only required
capabilities. It requires explicit providers, models, `/v1/models`, and
`/v1/responses`; it does not change an already issued key. The older Codex
Protocol Pilot control remains specific to its OpenAI 0.147 profile. See the
[Qwen Codex runbook](runbooks/codex-qwen38.md). Key creation and key rotation
support explicit email-delivery modes: `none`, `pending`, `send-now`, and
`enqueue`. `none` renders a no-cache result page that shows the plaintext
gateway key exactly once. `pending` creates a pending `email_deliveries` row
linked to the encrypted one-time secret and still shows the plaintext once.
`send-now` sends through the configured SMTP delivery service and suppresses
browser plaintext display. `enqueue` queues the Celery key delivery task with IDs
only and suppresses browser plaintext display. Existing pending/failed key email
deliveries can be sent now or enqueued from the email delivery detail page only
when a valid unconsumed one-time secret is still available. Those actions require
CSRF plus explicit confirmation, never accept plaintext key input, and enqueue
IDs only. Email delivery persists an in-progress state before SMTP. SMTP failure
before acceptance leaves the secret retryable, but possible SMTP acceptance
followed by database finalization failure is marked `ambiguous` and is not
automatically retried; rotate the key if receipt cannot be confirmed. Key detail pages include
CSRF-protected POST actions to suspend, activate, and permanently revoke keys,
update validity windows, update PostgreSQL-backed hard quota limits, reset usage
counters, and rotate keys through the existing key service and audit behavior.
The key create page and key-detail request-policy editor now use selectable
provider, endpoint, and route-backed model controls sourced from local enabled
provider configs and local enabled routes only; they do not fetch upstream
provider catalogs. Provider, endpoint, and model allow-lists remain separate
policy dimensions, and `/v1/models` remains distinct from model-backed
generation endpoints. Advanced manual policy strings remain available as a
fallback.
Usage reset preserves usage ledger rows; reserved-counter reset requires an
additional admin repair confirmation. Hard quota limit updates are distinct from
Redis operational rate-limit policy. Owner, institution, and
cohort pages show safe record metadata and key count summaries, and their
create/edit forms require CSRF plus a non-empty audit reason. Institution forms
manage only `name`, `country`, and `notes`; cohort forms manage only `name`,
`description`, `starts_at`, and `ends_at`; owner forms manage only
`name`, `surname`, `email`, optional `institution_id`, `external_id`, `notes`,
and `is_active`. Cohorts are standalone in the current schema and are not linked
directly to institutions; owners can reference institutions but not cohorts.
The forms reject secret-looking notes/metadata, write safe audit rows through
service-layer logic, do not create keys inline, and do not modify historical
usage snapshots. Provider pages
allow CSRF-protected metadata create/edit/enable/disable actions and may show
`api_key_env_var` names, but never provider key values. Route, pricing, and FX
catalog pages no longer share the same mutation status: model route pages allow
CSRF-protected create/edit/enable/disable actions for local route rows, pricing
pages allow CSRF-protected create/edit/enable/disable actions for local pricing
rows, and FX pages allow CSRF-protected create/edit actions for local FX rows.
Route rows affect future `/v1` model
resolution through the existing resolver; pricing rows affect future local cost
estimates, quota reservation, and accounting through the existing pricing
service. FX rows affect future local EUR conversion through the existing FX
lookup path, and unknown FX conversion still fails closed for cost-limited keys.
The current FX schema has no enabled state; validity windows control whether an
FX row is active. Route and pricing forms reference provider config rows and env
var names but never provider key values. FX forms do not accept provider key
values and do not call external FX APIs. The FX import preview page validates
CSV/JSON FX metadata without writing rows; confirmed FX import execution
re-validates server-side, requires explicit confirmation plus an audit reason,
and creates rows only after every row validates. Usage and audit pages include
CSRF-protected CSV metadata exports for the current filters. Exports require
explicit confirmation and a non-empty audit reason, write safe export audit rows,
enforce configured row caps, and mitigate CSV formula injection. Exported usage
and audit CSVs exclude prompts, completions, raw request/response bodies, email
bodies, plaintext key material, token hashes, one-time-secret material, provider
key values, password hashes, and session tokens. Usage, audit, and email
delivery pages show safe local metadata only and do not call providers or
external services. Chat Completions streaming live-burn telemetry is reported
from existing PostgreSQL usage ledger metadata: usage list/detail pages show
safe stopped-status and estimate fields, usage CSV exports include safe
`chat_live_burn_*` columns, and `slaif-gateway usage live-burn-summary` prints
aggregate counts and sums. These reports do not store or render streamed
chunks, prompts, completions, tool arguments, raw bodies, secrets, or raw
live-burn metadata JSON.

Arbitrary old-key dashboard email resend actions, bulk key send-now execution,
external FX refresh workflows, standalone
email-delivery mutation pages beyond the existing send-now/enqueue actions,
owner/institution/cohort delete or anonymization workflows, and usage/audit
dashboard mutation workflows beyond audited CSV exports are not implemented yet. Admin
sessions are stored server-side in PostgreSQL with only
HMAC-hashed session and CSRF tokens. State-changing admin forms use CSRF
protection. Failed admin login attempts and temporary lockout events are tracked
through PostgreSQL audit rows by normalized email and client IP; Redis is not
required for this admin protection. Login failure and lockout messages remain
generic and do not reveal whether an account exists or how many attempts remain.

Current v1 admin role semantics are intentionally simple except for three
targeted, server-enforced `superadmin` boundaries: the ENTIRE admin
accounts area (every account view and action, G17/218), the
confirm-and-apply step of the accounting operations area (G14/216), and the
catalog workspace's reviewed catalog-refresh apply and custody cleanup
actions (G15/217). Every other dashboard or admin CLI action remains
available to all active admin roles; ordinary admins receive a fixed safe
refusal only at those targeted surfaces. There is no automatic elevation: a
superadmin is created explicitly (CLI `admin create --superadmin` or the
console create-account form with its explicit privileged-role
acknowledgement). Inactive admin accounts cannot log in, and revoked or
expired admin sessions cannot access admin routes. Operators should protect
every active admin account as highly privileged until future RBAC or MFA
hardening is implemented and documented.

## Catalog Refresh (Admin GUI, 217-a)

The admin dashboard "Catalog workspace" (`/admin/operations/catalog/`) is
the G15 GUI for the [catalog refresh workflow](catalog-refresh.md) and the
[provider catalog proposals](provider-catalog-proposals.md) workflow. It is
**default-off** and feature-local: an enabled-but-incomplete or unsafe setup
leaves every ordinary app route usable and fails the catalog surface closed
with useful setup help (zero dispatch, network, or mutation). The routes
remain registered while disabled — an authenticated operator gets the
disabled/setup-help page — but no catalog work (no dispatch, no jobs, no
apply, no custody changes) is permitted until setup is `ready`.

| Setting | Default | Meaning |
| --- | --- | --- |
| `CATALOG_REFRESH_GUI_ENABLED` | `false` | enable the GUI catalog workspace |
| `CATALOG_REFRESH_ROOT` | unset | operator-owned `0700` custody root, OUTSIDE the repository source tree and any local PGDATA; opened only, never created or repaired |
| `CATALOG_REFRESH_SEAL_KEY` | unset | EXISTING operator-generated `0600` seal key, outside the repository and run tree |
| `CATALOG_REFRESH_MAX_ACTIVE_JOBS` | `1` | concurrent queued/running catalog jobs (1-16) |
| `CATALOG_REFRESH_MAX_RETAINED_RUNS` | `20` | retained sealed runs / proposal artifacts (1-500) |
| `CATALOG_REFRESH_MAX_TOTAL_BYTES` | `1073741824` | total custody bytes including reservations (64 MiB - 1 TiB) |
| `CATALOG_REFRESH_READ_ONLY_TIMEOUT_SECONDS` | `300` | read-only job time budget (10-3600) |

The `CATALOG_REFRESH_ROOT` and `CATALOG_REFRESH_SEAL_KEY` values must be
visible to the API service and every worker (the same mounted volume in
Docker Compose): read-only jobs execute in the worker while the API reads
the same custody state. After changing any of these settings,
recreate/restart the API and worker services; a reverse-proxy change (the
scoped nginx `client_max_body_size 48m` allowance for the bounded 8 MiB
bundle / 32 MiB baseline uploads) takes effect for new connections only
after the established proxy configuration-test + reload/recreate
procedure ([Deployment: Streaming And
Nginx](deployment.md#streaming-and-nginx)). Setup, mount, and OFFLINE
seal-key creation details are in
[Catalog Refresh: Admin GUI
workspace](catalog-refresh.md#admin-gui-workspace-g15-delivered-by-217-a).

The copy-ready new-install/upgrade procedure (dedicated volume ownership +
service UID, preserving or OFFLINE-creating the existing 0600 seal key
without printing/replacing it, the three GUI settings, API + all-worker
restart, the established proxy `nginx -t` + reload, setup-ready
verification, and same-key + runs backup) is in
[Deployment: Catalog Refresh Custody](deployment.md#catalog-refresh-custody-optional-default-off).

Optional bounded research-assisted proposal/collect configuration
(`CATALOG_REFRESH_RESEARCH_CLI_BIN`, `CATALOG_REFRESH_RESEARCH_ENDPOINT`,
`CATALOG_REFRESH_RESEARCH_MODEL`, `CATALOG_REFRESH_RESEARCH_AUTH_ENV`,
`CATALOG_REFRESH_RESEARCH_TIMEOUT_SECONDS`) is feature-local as well: an
incomplete or unsafe research configuration never takes unrelated
gateway/GUI or deterministic catalog collection down — the surface reports
research unavailable with safe setup guidance, and no unsandboxed fallback
or call happens until the full existing runner configuration is verified
safe (HTTPS endpoint, credential supplied only as an environment-variable
NAME, numeric bounds).

Role note: the workspace's mutating apply and custody-cleanup actions
enforce the EXISTING `superadmin` role (the documented exception to the
otherwise simple full-operator admin model; see
[Admin Access And Lockout](runbooks/admin-access.md)); inspection,
collect, review, verify, export, and proposal generation remain available
to ordinary signed-in admins.

## Email, Celery, And SMTP
-
- `ENABLE_EMAIL_DELIVERY` enables SMTP key delivery workflows.
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`,
  `SMTP_USE_TLS`, `SMTP_STARTTLS`, and `SMTP_TIMEOUT_SECONDS` configure SMTP.
- `EMAIL_KEY_SECRET_MAX_AGE_SECONDS` controls encrypted one-time key delivery
  secret lifetime.
- `CELERY_BROKER_URL` configures the Celery broker; when unset, Celery can use
  `REDIS_URL`.
- `CELERY_RESULT_BACKEND` is optional and can remain empty.

Use Mailpit or another fake/local SMTP service for development and tests. Celery
task payloads contain IDs only, never plaintext gateway keys. Lost keys cannot
be resent; rotate and send a replacement key. In-progress or ambiguous delivery
rows are not retried automatically, preventing duplicate key emails after
possible SMTP acceptance.

The checked-in `.env.example` uses the Docker Compose hostname `mailpit` and
port `1025`. From the host, the Compose Mailpit SMTP port is published as
`localhost:1025` and the web UI is available at `http://localhost:8025` by
default. Override `MAILPIT_SMTP_HOST_PORT` or `MAILPIT_WEB_HOST_PORT` if those
ports are already in use.

## Scheduled Reconciliation

Scheduled reconciliation is a Celery/Celery Beat foundation for existing
operator reconciliation workflows:

- `ENABLE_SCHEDULED_RECONCILIATION=false` disables all Beat entries by default.
- `RECONCILIATION_DRY_RUN=true` keeps scheduled reconciliation in reporting mode
  unless explicitly changed.
- `RECONCILIATION_INTERVAL_SECONDS` controls the Beat interval when scheduling
  is enabled.
- `RECONCILIATION_EXPIRED_RESERVATION_LIMIT` and
  `RECONCILIATION_PROVIDER_COMPLETED_LIMIT` cap batch size.
- `RECONCILIATION_EXTERNAL_TOOL_HOLD_LIMIT=100` caps the scheduled external-tool
  hold inspection batch. Inspection never auto-executes or repairs holds.
- `RECONCILIATION_EXPIRED_RESERVATION_OLDER_THAN_SECONDS` and
  `RECONCILIATION_PROVIDER_COMPLETED_OLDER_THAN_SECONDS` can ignore very recent
  candidates.
- `RECONCILIATION_AUTO_EXECUTE_EXPIRED_RESERVATIONS=false` and
  `RECONCILIATION_AUTO_EXECUTE_PROVIDER_COMPLETED=false` keep mutation disabled
  by default.
- `ENABLE_RECONCILIATION_ALERTS=false` disables external alert delivery by
  default.
- `RECONCILIATION_ALERT_WEBHOOK_URL` configures an optional generic JSON
  webhook. Treat this URL as a secret if it contains tokens. When alerts are
  enabled, the URL must use `http` or `https`; production deployments should use
  `https`.
- `RECONCILIATION_ALERT_WEBHOOK_TIMEOUT_SECONDS=10` bounds the outbound webhook
  request.
- `RECONCILIATION_ALERT_MIN_EXPIRED_RESERVATIONS=1` and
  `RECONCILIATION_ALERT_MIN_PROVIDER_COMPLETED=1` set the backlog thresholds for
  sending an alert.
- `RECONCILIATION_ALERT_MIN_EXTERNAL_TOOL_HOLDS=1` sets the minimum external-tool
  hold count for an alert.
- `RECONCILIATION_ALERT_INCLUDE_IDS=false` keeps alert payloads counts-only by
  default. When enabled, payloads include only safe reservation/usage-ledger IDs,
  never keys, provider secrets, prompts, completions, encrypted payloads, nonces,
  or email bodies.
- `PRICING_IMPORT_MAX_BYTES=1048576` caps dashboard pricing import preview and
  execution uploads/pasted content.
- `PRICING_IMPORT_MAX_ROWS=1000` caps dashboard pricing import preview and
  execution row counts.
- `ROUTE_IMPORT_MAX_BYTES=1048576` caps dashboard route import preview and
  execution uploads/pasted content.
- `ROUTE_IMPORT_MAX_ROWS=1000` caps dashboard route import preview and
  execution row counts.
- `FX_IMPORT_MAX_BYTES=1048576` caps dashboard FX import preview and
  execution uploads/pasted content.
- `FX_IMPORT_MAX_ROWS=1000` caps dashboard FX import preview and execution row
  counts.
- `KEY_IMPORT_MAX_BYTES=1048576` caps dashboard bulk key import preview and
  execution uploads/pasted content.
- `KEY_IMPORT_MAX_ROWS=1000` caps dashboard bulk key import preview and
  execution row counts.

With only `ENABLE_SCHEDULED_RECONCILIATION=true`, Celery Beat schedules backlog
inspection/reporting. Automatic repair of expired pending reservations or
provider-completed finalization-failed rows requires the matching auto-execute
flag and `RECONCILIATION_DRY_RUN=false`. The scheduled tasks reuse
`ReservationReconciliationService`, do not call providers, and do not expose
plaintext gateway keys, provider keys, token hashes, encrypted payloads, nonces,
prompts, completions, or email bodies in task payloads/results. Manual CLI
reconciliation remains available and is still the operator review path for
unexpected accounting failures.

Dashboard pricing import preview is CSRF-protected and dry-run only. It accepts
CSV, JSON, or TSV content, validates every row, parses money values from strings, and
rejects unknown fields or secret-looking source/notes/metadata values. It does not
write `pricing_rules`, does not create audit rows, and does not call external
pricing or provider APIs.

Dashboard bulk key import preview is CSRF-protected and dry-run only. It accepts
CSV or JSON key-creation rows and validates owner references, optional cohort
references, validity windows, hard quota values, allowlist policy fields, Redis
rate-limit policy fields, Chat Completions streaming live-burn policy fields,
email delivery modes, upload size, and row count. It
rejects unknown fields, gateway-key-looking input, provider-key-looking input,
and secret-looking notes/metadata/policy values. Preview does not generate
plaintext keys, does not write `gateway_keys`, `one_time_secrets`,
`email_deliveries`, or audit rows, does not enqueue Celery tasks, does not send
email, and does not call providers. Dashboard bulk key import execution uses the
same parser and validation rules, requires CSRF, explicit import confirmation,
one-time plaintext display confirmation when browser plaintext will be shown,
and a non-empty audit reason, and only creates keys after all rows validate.
Execution supports `none`, `pending`, and `enqueue` email modes. Bulk `send-now`
remains future work and rejects before mutation. Plaintext keys are shown once
on a no-cache result page for `none` and `pending` rows, are suppressed for
`enqueue` rows, and are not stored in PostgreSQL, audit rows, cookies, sessions,
URLs, email delivery rows, logs, or Celery payloads. Bulk `enqueue` creates
one-time secrets and pending email delivery rows, then queues Celery tasks with
IDs only; SMTP is not called in the admin HTTP request.

Optional bulk import fields
`chat_streaming_live_burn_enabled`,
`chat_streaming_live_burn_cost_margin_eur`, and
`chat_streaming_live_burn_token_margin` use the same validation and persisted
metadata shape as the Admin/CLI per-key Chat policy. Omitted fields default to
enabled with zero margins. Disabled monitoring preserves supplied margins in
metadata but ignores them at runtime.

Dashboard pricing import execution is also CSRF-protected and uses the same
parser/validation rules as preview. Execution requires explicit confirmation
and a non-empty audit reason, then re-parses the submitted upload or pasted
content server-side instead of trusting preview HTML or client-side
classification. The current dashboard execution workflow is all-or-nothing and
create-only: if any row is invalid, duplicated, overlapping, disabled, or would
require an update/replace decision, no rows are written. Successful creates go
through the pricing service and write safe audit rows.

Dashboard FX import preview is CSRF-protected and dry-run only. It accepts CSV
or JSON content, validates every row, parses rate values from Decimal strings,
normalizes three-letter currency pairs, and rejects unknown fields, same-currency
pairs, invalid validity windows, non-positive rates, and secret-looking
source/note/metadata values. It does not write `fx_rates`, does not create audit
rows, does not call external FX APIs or providers, and does not change FX lookup
runtime behavior.

Dashboard FX import execution is also CSRF-protected and uses the same
parser/validation rules as preview. Execution requires explicit confirmation
and a non-empty audit reason, then re-parses the submitted upload or pasted
content server-side instead of trusting preview HTML or client-side
classification. The current dashboard execution workflow is all-or-nothing and
create-only: if any row is invalid, duplicated, conflicting, or would require an
update/replace decision, no rows are written. Successful creates go through the
FX service and write safe audit rows. Confirmed FX imports affect future EUR
conversion through the existing FX lookup path.

Dashboard route import preview is CSRF-protected and dry-run only. It accepts
CSV, JSON, or TSV content, validates every row, verifies provider references against
provider config rows, and rejects unknown fields, invalid match types, invalid
endpoints, negative priorities, and secret-looking capabilities/metadata/source
or notes values. It does not write `model_routes`, does not create audit rows, does not
call providers, and does not change route resolution runtime behavior.

Dashboard route import execution is also CSRF-protected and uses the same
parser/validation rules as preview. Execution requires explicit confirmation
and a non-empty audit reason, then re-parses the submitted upload or pasted
content server-side instead of trusting preview HTML or client-side
classification. The current dashboard execution workflow is all-or-nothing and
create-only: if any row is invalid, duplicated, conflicting, or would require an
update/replace decision, no rows are written. Successful creates go through the
route service, receive explicit Chat Completions capability metadata when the
route is for `/v1/chat/completions`, and write safe audit rows. Confirmed
imports can affect future model resolution through the existing resolver; route
resolution runtime semantics are otherwise unchanged. Capability metadata is
separate from endpoint/model/provider allowlists and does not enable hosted
tools, multimodal/audio/file inputs, non-default service tiers, or multiple
choices unless the route explicitly enables the dedicated capability.

Dashboard usage and audit CSV exports are capped by:

- `ADMIN_USAGE_EXPORT_MAX_ROWS` defaults to `10000`.
- `ADMIN_AUDIT_EXPORT_MAX_ROWS` defaults to `10000`.

Both values must be positive integers. The optional form-level export limit must
also be positive and cannot exceed the configured cap.

`slaif-gateway usage live-burn-summary` is a read-only Chat Completions
streaming report over usage ledger metadata. It supports the same safe usage
filters as the usage summary command and has `--json` output. Prometheus
runtime live-burn counters remain future work; no additional configuration is
required for this reporting slice.

Optional reconciliation alerts are operator-visibility only. They are generated
from the inspection task, do not call providers, do not send email, and do not
change quota/accounting state. The first supported sink is a generic JSON
webhook; Slack, PagerDuty, and other product-specific integrations can be wired
through an operator-managed bridge.

## Operator Request Capture

Operator-controlled, default-OFF full incoming-request capture for bounded
incident diagnostics. It is a local filesystem facility, not a log, and it
adds no database schema, admin UI, remote export, or dependency.

| Setting | Default | Meaning |
| --- | --- | --- |
| `REQUEST_CAPTURE_ENABLED` | `false` | Master switch. Must be enabled, the directory valid, and **all API workers restarted** before any window can be armed. |
| `REQUEST_CAPTURE_DIR` | empty | Absolute, operator-owned `0700` directory shared by every API worker (dedicated writable mount). Symlinked roots, non-owned or non-regular control files, and paths outside the operator's control refuse safely and keep the facility off. |
| `REQUEST_CAPTURE_BODY_BUDGET_BYTES` | `10485760` (10 MiB) | Per-capture budget for **original request body bytes** (hard cap 64 MiB). The stored base64 body plus metadata form a derived per-capture envelope (a positive reservation computed from this budget) that is counted against the total storage budget, not against this original-byte ceiling. |
| `REQUEST_CAPTURE_TOTAL_STORAGE_BYTES` | `20971520` (20 MiB) | Total on-disk budget for all sessions in the root; claims and actual publications are both bounded by it under one lock. |
| `REQUEST_CAPTURE_MAX_COUNT` | `100` | Maximum finite request count per armed window. |
| `REQUEST_CAPTURE_MAX_TTL_SECONDS` | `3600` | Maximum absolute expiry (seconds) per armed window. |
| `REQUEST_CAPTURE_DEPLOYED_REVISION` | empty | Operator-declared deployed revision recorded in every capture record; empty records as `unknown` and is never inferred from a checkout. |
| `REQUEST_CAPTURE_REVISION_PROVENANCE` | `operator-unspecified` | Free-text provenance label recorded with the revision. |
| `REQUEST_CAPTURE_APP_VERSION` | empty | Overrides the app version recorded in capture records; empty resolves the installed package version. |

Behavioral guarantees:

- **Default OFF, finite, expiring.** A capture window exists only after an
  operator arms one with an exact endpoint path, optional verified-key UUID
  filter, finite count, and finite TTL. Exhaustion and expiry survive worker
  restarts and never re-arm.
- **Restart matrix.** `REQUEST_CAPTURE_ENABLED`, `REQUEST_CAPTURE_DIR`, and
  the revision provenance take effect only after **all** API workers restart
  (and the process actually reloaded them). `arm` / `status` / `stop` /
  `cleanup` / `inspect` operate on the shared manifest and need **no**
  restart. A running worker keeps the settings it started with.
- **No impact on the request.** The observer is a pure ASGI tee: the
  application is called exactly once, request bytes are forwarded unchanged,
  and any capture failure (masking, storage, locking, permission) skips or
  marks the capture safely without changing auth, validation, admission,
  accounting, or forwarding.
- **Masking.** Known incoming authentication values (gateway Bearer token,
  `Cookie` secret values, `Proxy-Authorization` decoded credentials, explicit
  credential query/body fields) are replaced in every stored
  path/query/header/body byte; a recognized gateway key is replaced with its
  public hint (`prefix + public-id[:8] + ...***`) instead of `[REDACTED]`.
  Identifier-looking fields (`session`, `session_id`, `nonce`, `signature`)
  are preserved.
- **Incomplete bodies are not persisted.** When the body was not fully
  captured (budget truncation, client disconnect, application never consumed
  it, or a buffer failure), **no body bytes are stored**; the record carries
  `body_complete=false`, the precise `incomplete_reason`
  (`not_consumed` / `body_limit` / `client_disconnected` / `buffer_failure`),
  and the observed/buffered/stored byte counts. This is the safe path for a
  truncated prefix that could carry a near-complete credential in raw,
  percent-encoded, or JSON-escaped form.
- **Storage.** `0700` directory, `0600` files, atomic publication, no-follow
  regular-file checks on control and artifact paths, bounded non-blocking
  lock acquisition, and only-recognized-name cleanup. Each claim reserves a
  positive derived envelope (base64 body plus metadata) up front and the
  actual combined footprint is re-checked against both the per-capture
  envelope and the global total at publication; a failed write consumes the
  claim and leaves no partial artifact. Artifacts persist until explicit
  `cleanup`; expiry and exhaustion stop collection only.
- **Local-only diagnostics.** Rejection facts (structured additional-tools
  taxonomy failures, bounded JSON parser/schema facts, public error
  code/param/message/status, generic local errors) are recorded on the
  request scope and land in the record sidecar only. They change no public
  response. No request content is written to logs, metrics, the database, or
  the admin UI; inspecting artifacts is always an explicit local action (the
  bounded CLI `inspect` command, or direct file access under the
  `0700`/`0600` boundary).

See [Operator runbook: incoming request capture](runbooks/incoming-request-capture.md)
and [Verification: incoming request capture](verification/incoming-request-capture.md).

## Request Failure Diagnostics (default OFF)

Bounded, content-free failure-metadata recording for `/v1` requests. When
enabled, a best-effort terminal-outcome observer writes at most ONE bounded
typed record per failed request (unattributable authentication failure,
endpoint/model/capability denial, unsupported tool or capability, context-
window rejection, replay-reference rejection, or an unsupported streaming
event after HTTP 200). It exists so an operator can later inspect *why* a
failed request was rejected, by ID. It stores NO request or response
content: no bodies, prompts, tool arguments or results, media, headers,
queries, raw path values, or credentials. Successful completions are never
recorded, and the facility complements (never replaces or arms) the
[Operator Request Capture](#operator-request-capture) facility, which is the
only request-content exception.

| Setting | Default | Meaning |
| --- | --- | --- |
| `REQUEST_DIAGNOSTICS_ENABLED` | `false` | Master switch. Must be `true` and **all API workers restarted** before any new record is written. Disabling recording never prevents reading or cleaning retained records. |
| `REQUEST_DIAGNOSTICS_RETENTION_SECONDS` | `604800` (7 days) | Retention window (1 .. 2,592,000). Expired rows are filtered from lookups and physically pruned on writes and by the explicit `slaif-gateway diagnostics cleanup` command. |
| `REQUEST_DIAGNOSTICS_MAX_RECORDS` | `10000` | Hard retained-record cap (1 .. 100000), enforced under concurrent writers by a small nonblocking transactional capacity lock plus bounded expiry pruning and oldest eviction; an insert never exceeds the cap. |
| `REQUEST_DIAGNOSTICS_WRITE_TIMEOUT_MS` | `100` | Bounded best-effort write budget (10 .. 1000 ms). A slow or failing store must never change the original HTTP/SSE response status/body, admission, accounting, or cancellation; the awaited write adds only this bounded, disclosed overhead (see Latency honesty below). |

Behavioral guarantees:

- **Default OFF, failures only.** Nothing is recorded until the switch is
  enabled and loaded; when on, only failed terminal outcomes produce
  records. The typed service boundary rejects unknown fact fields (such a
  write is dropped, never guessed); unsafe or unknown *values* of optional
  fields (code/reason/param/path) are projected to unavailable while the
  remaining failure facts are preserved. The serialized record is hard-
  bounded to 8 KiB.
- **No impact on the request result.** The write runs in an independent,
  bounded, best-effort transaction — never the request's accounting
  transaction. A failed insert, timeout, unavailable schema/database,
  capacity contention, or cleanup error never changes the original result,
  admission, accounting, or cancellation; `CancelledError` is never
  suppressed; there are no background tasks, queues, retry loops, or
  schedulers.
- **Honest drop policy.** A repeat of a retained row (same stable server
  diagnostic ID) is an idempotent no-op checked BEFORE any pruning, so it
  can never evict the row it duplicates (the unique constraint remains the
  race fallback for concurrent writers). Otherwise, under the capacity lock
  the writer first prunes a bounded batch of expired rows (its own phase
  bound), and only when at/above the cap evicts a bounded number of the
  oldest rows (`count - cap + 1`, capped by its own per-write phase bound)
  and recounts. If it still cannot make room, the NEW record is dropped
  (`DROPPED_CAPACITY`) rather than exceeding the cap; that capacity drop
  COMMITS the bounded prune it already performed without inserting.
  Pre-existing excess (e.g. after the operator lowers
  `REQUEST_DIAGNOSTICS_MAX_RECORDS` beyond what one write's bounded phases
  clear) therefore drains across subsequent non-repeat writes, never by an
  unbounded sweep. Capacity-lock acquisition makes at most three bounded
  nonblocking attempts with 10 ms retry intervals, all inside the single
  configured awaited-write budget (no background jobs, no unbounded
  retries, no queue, no scheduler).
- **No background expiry daemon.** Expired records stay in the table until
  the bounded prune-on-write or an explicit `diagnostics cleanup` removes
  them; idle storage needs repeated cleanup. Cleanup affects this table
  only.
- **Latency honesty.** Recording is awaited at response completion, so a
  recorded failure adds up to the write timeout (plus bounded cleanup) to
  the completion path — it is not zero latency, and no performance or
  zero-delay qualification is claimed. The 100 ms default is tight by
  design: a cold first-connection statement preparation can legitimately
  exceed the budget and be dropped as `DROPPED_TIMEOUT`; local functional
  PostgreSQL verification uses the maximum allowed 1000 ms.
- **Startup-scoped.** These are startup configuration, read once per API
  worker process; the operator MUST configure them consistently across all
  API workers (the facility does not detect or reconcile per-worker
  differences). A running worker keeps the settings it started with. In
  Docker Compose,
  changing them in the container's `.env` requires **recreating** the
  affected containers (restarting the same container does not reload
  `env_file`); a plain process restart takes effect only when it is actually
  supplied the changed environment.
- **Reads work while disabled.** `diagnostics status` distinguishes
  recording-disabled, store-unavailable, and empty retained dataset;
  `diagnostics request show` reads retained records even when recording is
  off. A lookup ID never establishes authentication authority; ambiguous
  client-ID matches are bounded at 100 candidates with an honest
  count/overflow and the stable gateway diagnostic IDs offered for
  disambiguation.
- **Status reflects the calling process, not live workers.** The
  `recording_enabled` reported by `status` is the setting loaded by the
  CALLING CLI process, not a live inspection or acknowledgement of the API
  workers (the store has no worker heartbeat or configuration registry).
  Run the CLI in the intended deployment environment, and keep the workers
  on consistent, reloaded settings; retained rows alone cannot prove the
  current recording state of any worker.

CLI reference: [cli-reference.md](cli-reference.md) (Codex and diagnostics).
Verification: [Verification: content-free request-failure diagnostics](
verification/2026-10-29-cli-request-diagnostics.md).

## Demo Snapshot Worker (default OFF)

Objective 221 worker-only bounded private demo PostgreSQL snapshots.
Reading these settings never creates a snapshot. Every field must be
explicitly configured (absolute paths) and `DEMO_SNAPSHOT_ENABLED` must be
true or the worker refuses with a safe finite code. The normal API image
and default deployment have no PostgreSQL client tooling; see
`docs/demo-admin.md` (Demo snapshot worker) for the full trust-boundary
and operator-setup reference.

| Setting | Default | Meaning |
| --- | --- | --- |
| `DEMO_SNAPSHOT_ENABLED` | `false` | Master switch for the worker-only snapshot path. |
| `DEMO_SNAPSHOT_SOURCE_HOST` | empty | Live business PostgreSQL host (read-only source). |
| `DEMO_SNAPSHOT_SOURCE_PORT` | `5432` | Source port. |
| `DEMO_SNAPSHOT_SOURCE_DATABASE` | empty | Source business database. |
| `DEMO_SNAPSHOT_SOURCE_USER` | empty | Dedicated SELECT/USAGE-only source role (never a DML-capable role). |
| `DEMO_SNAPSHOT_TARGET_HOST` | empty | Separate demo PostgreSQL service host. |
| `DEMO_SNAPSHOT_TARGET_PORT` | `5432` | Target service port. |
| `DEMO_SNAPSHOT_TARGET_USER` | empty | Target admin user (worker-only; the only role that can read raw copies). |
| `DEMO_SNAPSHOT_TARGET_READER_ROLE` | empty | Closed-name identifier of the operator-created STATIC target-copy reader role (224-d). The worker requires it (fail-closed when missing/malformed) and grants ONLY that role `CONNECT`/`USAGE`/`SELECT` on ONE fully verified disposable copy, in one atomic transaction, only after the combined 222+223 proof. Nothing here creates roles; the role must be LOGIN with no privilege bits, no memberships, and must not be the target admin (see `docs/demo-admin.md`, Demo verified copy reader). |
| `DEMO_SNAPSHOT_PGPASSFILE` | empty | Absolute path to a restrictive (0600) pgpass file for the PG client tools; passwords never use argv or logs. |
| `DEMO_SNAPSHOT_CUSTODY_DIR` | empty | Absolute operator-owned `0700` custody directory outside the repo and databases. |
| `DEMO_SNAPSHOT_MAX_EXPORT_BYTES` | `268435456` (256 MiB) | Hard per-job export byte cap; the dump is killed before a complete claim can exceed it. |
| `DEMO_SNAPSHOT_MAX_ELAPSED_SECONDS` | `300` | Hard per-job elapsed-time cap covering create, dump and restore. |
| `DEMO_SNAPSHOT_RETENTION_SECONDS` | `3600` | Retention window for `RAW_UNVERIFIED` copies before expiry cleanup. |
| `DEMO_SNAPSHOT_MAX_COPIES` | `4` | Finite copy budget enforced on every run (oldest first). |
| `DEMO_SNAPSHOT_MAX_ROWS_PER_TABLE` | `100000` | Sanitizer per-table admission budget; positive, at most 5,000,000. Checked before materialization. |
| `DEMO_SNAPSHOT_MAX_TOTAL_ROWS` | `500000` | Sanitizer aggregate admission budget; positive, at most 20,000,000. No truncation or sampling. |

Behavioral guarantees: race-safe single-worker cross-process fence (kernel
`flock`); the dump is limited to the `public` business schema by a positive
allowlist (plus the two fixed trusted extensions required by migration
0001), so `demo_control` can never enter the archive; each raw copy is a
unique new database on the separate target, created closed and opened only
after `CONNECT` is revoked from `PUBLIC` and granted to the target user;
the separate-service contract is re-verified before every create (target
endpoint equal to the source endpoint, or the source database name
present in the target `pg_database` catalog, or an unverifiable check,
fails closed with `TARGET_NOT_SEPARATE` before any `CREATE DATABASE`);
the elapsed cap is one absolute deadline shared by create, dump and
restore; failures, cancellation, restarts and expiry never publish or leak
(raw database names, archive paths, DSNs and passwords are redacted from
all output); an incomplete dump is never marked complete; a completed copy
is `RAW_UNVERIFIED` until stages 222/223/224.

### Demo file stage (objective 223)

The 223 file worker reuses the full 221 configuration above (it is part
of the same worker; `DEMO_SNAPSHOT_ENABLED=true` and a valid 221 config
are required). Its OWN bounds are validated feature-locally in the file
worker path only: malformed optional file-stage values refuse the file
job with a safe finite code and can never break ordinary gateway startup
while the demo worker is disabled. The configured file SOURCES are the
existing operator settings (read-only): `CATALOG_REFRESH_ROOT` +
`CATALOG_REFRESH_SEAL_KEY` (both or neither), `SLAIF_BRANDING_DIR`,
`COMPLETION_SERVICE_PROFILE_DIR`, `UPSTREAM_LLM_PROFILES_FILE` — see
`docs/demo-admin.md` (Demo file-backed snapshot) for the per-source
display law and fail-closed codes.

| Setting | Default | Meaning |
| --- | --- | --- |
| `DEMO_SNAPSHOT_FILES_MAX_FILE_BYTES` | `33554432` (32 MiB) | Per-file byte cap for raw admission AND sanitized display bytes (1 MiB–128 MiB). |
| `DEMO_SNAPSHOT_FILES_MAX_TOTAL_BYTES` | `134217728` (128 MiB) | Aggregate byte cap across all captured files of one copy (64 MiB–4096 MiB); must be at least the per-file cap. |
| `DEMO_SNAPSHOT_FILES_MAX_ELAPSED_SECONDS` | `300` | ONE absolute elapsed deadline per copy covering capture, write and independent verification (10–3600 s). |

### Demo web worker control connection (objective 224-b)

The 224-b worker handoff commands (`demo-snapshot-worker
process-request` / `cleanup`) connect to the control database with a
dedicated WORKER-only PostgreSQL role — never the owner
`DATABASE_URL` credential. All five values must be set together for the
worker path (the 224-a role grant matrix is documented in
`docs/database-schema.md`); they are validated feature-locally in the
worker path only, so missing or malformed values refuse the worker
command with `WEB_WORKER_MISCONFIGURED` and can never affect ordinary
gateway startup while the demo worker is off. The code validates closed
PostgreSQL identifier syntax for the user and database (no interpolation
escape); the operator contract is that the worker role is granted
exactly the 224-a matrix on that database. The password is used only to
build the worker control connection URL and is never rendered in output,
logs or errors.

| Setting | Default | Meaning |
| --- | --- | --- |
| `DEMO_WEB_WORKER_CONTROL_HOST` | empty | Control PostgreSQL host for the worker role. |
| `DEMO_WEB_WORKER_CONTROL_PORT` | `5432` | Control PostgreSQL port. |
| `DEMO_WEB_WORKER_CONTROL_DATABASE` | empty | Control database name (the operator must grant the worker role the 224-a matrix on this database). |
| `DEMO_WEB_WORKER_CONTROL_USER` | empty | Dedicated worker-only control role (column-limited SELECT on account facts, UPDATE on its own request transitions, column-limited SELECT on session facts — never `token_hash`). |
| `DEMO_WEB_WORKER_CONTROL_PASSWORD` | empty | Worker role password; never emitted anywhere. |

### Demo web entry (objective 224-c)

The 224-c demo web entry is a purpose-built STANDALONE ASGI process
(`create_demo_app`) that serves the `/fakeadmin` entry surface
(login / wait / ready / previews / logout); from 224-e onward it ALSO
mounts the existing admin routers in this process, reachable
exclusively through the central server-side default-deny demo gate
(the complete current route/provenance state is documented at the top
of `docs/demo-admin.md`). It is DEFAULT OFF and is configured
entirely by its own environment prefix, deliberately separate from the
gateway `Settings`: nothing here runs unless `DEMO_WEB_ENABLED` is
true AND the complete control-connection set plus a strong cookie
secret are present; a misconfigured enabled demo refuses to start with
a safe finite error, and a malformed optional value (e.g. the port)
never breaks a default-off startup. The process registers no `/v1`
routes (its `/admin` routes are only the mounted read GUI behind the
demo gate), holds no owner `DATABASE_URL`, no worker credential, no
provider credential, no Redis and no catalog seal key, and a web
request never imports or spawns the privileged snapshot worker (the
224-b `process-request` CLI is the separate-process handoff). Its
database connections are the dedicated demo WEB control role (the
reviewed 224-a column grants) and, since 224-d, per-request
request-local read-only copy-reader connections bound to the
visitor's own verified copy (disposed after each response); both use
an explicit no-TLS `ssl=False` stage boundary: the operator must keep
the control and copy endpoints on a trusted private
loopback/Compose network. See `docs/demo-admin.md` (Demo web entry)
for the entry law, cookies and operator setup.

| Setting | Default | Meaning |
| --- | --- | --- |
| `DEMO_WEB_ENABLED` | `false` | Master switch for the demo web entry process. |
| `DEMO_WEB_CONTROL_HOST` | empty | Control PostgreSQL host for the web role (required when enabled). |
| `DEMO_WEB_CONTROL_PORT` | `5432` | Control PostgreSQL port (required to be a valid port when enabled). |
| `DEMO_WEB_CONTROL_DATABASE` | empty | Control database name (required when enabled; the operator must grant the web role the 224-a matrix on this database). |
| `DEMO_WEB_CONTROL_USER` | empty | Dedicated web-only control role (required when enabled). |
| `DEMO_WEB_CONTROL_PASSWORD` | empty | Web role password; never rendered anywhere (required when enabled). |
| `DEMO_WEB_COOKIE_SECRET` | empty | Independent cookie-signing secret, at least 32 characters (required when enabled); distinct from every other secret in the deployment. |
| `DEMO_WEB_COPY_HOST` | empty | Target COPY READER connection: the demo PostgreSQL service host (224-d; required when enabled). This is the copy reader role's OWN connection, never the worker's target-admin passfile, the source-export credential, the owner `DATABASE_URL`, Redis or a provider secret. |
| `DEMO_WEB_COPY_PORT` | `5432` | Copy reader connection port (required to be a valid port when enabled). |
| `DEMO_WEB_COPY_USER` | empty | The static target-copy reader role (must match the worker's `DEMO_SNAPSHOT_TARGET_READER_ROLE`); required when enabled. |
| `DEMO_WEB_COPY_PASSWORD` | empty | Copy reader role password; never rendered anywhere (required when enabled). |

Behavioral guarantees: every route 404s when zero fake-admin accounts
are enabled (no credential or existence oracle); login verifies the
credential with the precomputed uniform-cost Argon2id path, one
constant failure message, a bounded attempt window, signed
double-submit CSRF and finite body/field bounds; the wait surface
rechecks the live account fence (enabled, credential generation) on
EVERY poll and issues exactly one session at the verified moment; every
page revalidates the session on use; logout revokes idempotently and
clears all demo cookies. 224-d adds the read-only copy preview
(`/fakeadmin/copy-preview`): bounded counts from the session's ONE
verified copy under the SELECT-only reader role, per-request
read-only connection (disposed after use, `Cache-Control: no-store`),
and one safe note for any unreadable/expired/wrong binding — no target
name, DSN or internal error ever reaches the page.

### Demo admin core read gate (objective 224-e)

224-e introduces NO new settings. The standalone demo web process
additionally mounts the existing admin routers behind a central
server-side default-deny gate and serves a first, bounded set of
database-backed admin pages (dashboard, the four core lists, their
canonical-UUID detail pages and the record-choices lookup) read-only
from the session's verified copy under the same `DEMO_WEB_COPY_*`
reader connection (request-local sessionmaker, database-side
read-only, disposed after each response). Every other admin path
stays default-denied, every unsafe method is a pre-handler no-op.
(That 224-e stage was the first bounded page set; the CURRENT demo
GUI state after objective 224 is the full read-only admin surface
documented at the top of `docs/demo-admin.md`.) 224-f adds no
settings either: it admits seven more
database-backed list/detail sections under the same reader
connection and makes every dynamic `/admin` response
`Cache-Control: private, no-store` (revisioned `/admin/static`
assets keep their own cache policy).

224-g adds NO new settings either: the worker's target-only display
ingest reuses the existing file-job bounds
(`DEMO_SNAPSHOT_FILES_MAX_FILE_BYTES`,
`DEMO_SNAPSHOT_FILES_MAX_TOTAL_BYTES`,
`DEMO_SNAPSHOT_FILES_MAX_ELAPSED_SECONDS` - the last as the ONE
finite ingest deadline) and the worker's existing target-admin
passfile credential, and the web display reader reuses the existing
`DEMO_WEB_COPY_*` reader connection. It publishes the 223-verified
sanitized display leaves into a target-only `demo_display` schema
inside the exact disposable copy (no source/ordinary-DB schema
change) and adds the metadata-only `/fakeadmin/files-preview` page
(`no-store`; no body rendering).

## Production Notes

- Never commit `.env`.
- Never commit real provider keys, gateway keys, SMTP passwords, HMAC secrets,
  session secrets, or one-time-secret encryption keys.
- Rotate provider keys immediately if leaked.
- Rotate HMAC secrets carefully; removing an old version invalidates keys that
  were created with that version.
- Docker Compose packaging is provided for local/development service layout.
  API, worker, and scheduler containers do not run migrations automatically; use
  `slaif-gateway db upgrade` as an explicit operator step.
- Use HTTPS and a reverse proxy in production. The checked-in Nginx example
  keeps `/readyz` private-network allowlisted and denies `/metrics` by default;
  review and tighten those controls for the target network.
- Configure SSE streaming without proxy buffering.

## Optional Browser Test Configuration

Playwright admin dashboard smoke tests are opt-in. Normal unit, integration, and
OpenAI-compatible E2E tests do not require browser installation. To run the
browser smoke suite, install Chromium explicitly and provide a safe PostgreSQL
test database through `TEST_DATABASE_URL`:

```bash
python -m playwright install chromium
TEST_DATABASE_URL="postgresql+asyncpg://..." python -m pytest tests/browser -m playwright
```

The suite starts a local FastAPI server and uses safe dummy data only. It does
not use `DATABASE_URL` for destructive setup, call real OpenAI/OpenRouter
providers, or send real email.

## Parallel Test Workflow

Serial pytest commands remain supported. For faster local and CI unit runs,
install development dependencies and use the explicit pytest-xdist wrapper:

```bash
python -m pip install -e ".[dev]"
scripts/test-unit-parallel.sh
```

The unit wrapper computes the default worker count as `min(20, visible CPU
cores)` with a minimum of one worker. Override the worker count or distribution
strategy when needed:

```bash
PYTEST_XDIST_WORKERS=1 scripts/test-unit-parallel.sh
PYTEST_XDIST_WORKERS=20 scripts/test-unit-parallel.sh
PYTEST_XDIST_ARGS="--dist loadscope" scripts/test-unit-parallel.sh
```

`make test-unit-parallel` calls the same wrapper. `scripts/test-parallel-safe.sh`
and `make test-parallel-safe` run unit tests in parallel, then run integration,
E2E, and Playwright browser suites serially. The database and browser suites stay
serial by default because they share PostgreSQL, Redis, and browser resources
unless a future per-worker isolation workflow proves parallel execution safe.
Skipped browser tests still do not count as browser coverage. DB-backed tests
must use `TEST_DATABASE_URL`; the parallel wrappers do not create, drop, or
mutate databases and must not use `DATABASE_URL` for destructive setup.
See [`docs/testing-parallelism.md`](testing-parallelism.md) for the current
parallel-safety analysis and the per-worker database isolation plan.

## GitHub CI Configuration

The checked-in GitHub Actions workflows install the package with `.[dev]`, run
unit tests through `scripts/test-unit-parallel.sh`, run lint/Alembic checks, and
run PostgreSQL-backed integration, OpenAI-compatible E2E, Playwright browser, and
Docker Compose smoke jobs without real provider keys. CI database jobs use
`TEST_DATABASE_URL`, not `DATABASE_URL`, and Redis-backed tests use
`TEST_REDIS_URL`.

The Docker smoke job copies `.env.example` to `.env` and uses only development
placeholders. It does not call providers or send real external email.

## Generic OpenAI-Compatible Backend Setup

An operator can explicitly preview and configure an existing generic
`openai_compatible` provider with `slaif-gateway providers discover-models
<provider> --json` or the provider detail page's discovery wizard. The preview
performs one bounded `GET <base_url>/models` request with the server-side
bearer environment variable, follows no redirects, and does not mutate
catalog state. Admin confirmation re-probes the provider and creates selected
conservative Chat/Responses route and pricing rows in one PostgreSQL
transaction.

The wizard supports `chat_text_v1`, `responses_text_v1`,
`chat_and_responses_text_v1`, and
`chat_and_responses_vision_inline_v1`, plus operator-confirmed local-zero or
explicit EUR pricing. The vision-inline preset adds only the existing Chat
`chat_image_inputs` and Responses `image_input` capabilities; the reserved
broad multimodal flags remain false. It does not enable remote URL fetches, files, audio, hosted tools, or Codex
capabilities. Routes are disabled unless the operator separately confirms
enabling an unqualified configuration. This is setup metadata, not model or
endpoint qualification; Objective 020 records `mocked_conformance` only, and
Objectives 022–023 own named live targets. Generic HTTP LAN use still requires
explicit audited acknowledgement and operator-owned firewall/reverse-proxy
controls.

Operator-defined `openai_compatible` provider configs store only the name of
the environment variable containing the backend bearer secret. The generic
runtime requires an exact `http(s)://host[:port]/v1` base URL, does not follow
redirects, and requires explicit confirmation plus a non-empty audit reason
for generic HTTP LAN use. This foundation does not qualify models or inherit
OpenAI hosted tools or OpenRouter provider-reported cost authority.

### Codex replay-reference lifetime

`CODEX_REPLAY_REFERENCE_TTL_SECONDS` controls how long newly persisted HMAC-only
Codex replay ownership references remain usable. The default is 31,536,000 seconds
(365 days); accepted values are 1 through 31,536,000 seconds (365 days). The packaged default and `.env.example` both select one year; an explicit
operator override may shorten it.
Restart application processes after changing it. No database schema migration
is required. Existing row expiry timestamps do not change automatically.

Longer lifetimes retain more metadata and widen the time during which an
otherwise authorized same-key client can replay old items. Normal key validity,
revocation, capability, provider/route/model, and finalized-accounting checks
remain mandatory. No plaintext IDs, prompts, results, or encrypted reasoning
are added to storage. Preserve the referenced HMAC secret versions for as long
as these references must remain usable. A deleted row or unavailable secret
cannot be recovered by increasing the lifetime.

An operator extending existing references must audit the action, preserve their
original creation time, key ownership, route and ledger linkage, and choose an
expiry no later than the original creation time plus the new retention period.
Do not blindly extend from the time of the update.

### Codex replay delivery barrier

For gated Codex streams, the first tool-item event (or reasoning-item event
when encrypted replay is enabled) starts an in-memory delivery barrier. All
subsequent provider events stay in order behind it until authoritative usage
is finalized and the validated same-key replay references commit. Text before
the barrier and text-only responses continue streaming immediately. Pending
content is never written to files, logs, metrics, or database columns.

`CODEX_REPLAY_STREAM_BUFFER_MAX_BYTES` bounds the queued UTF-8 SSE bytes **per
request**: default 67,108,864 (64 MiB), minimum 1,024, maximum 268,435,456
(256 MiB). Budget this memory together with concurrent requests. An overflow
fails with `responses_codex_replay_delivery_buffer_exceeded`, discards the
uncommitted tail, and follows existing interrupted-usage accounting. This is
an operational memory budget, independent of model token/context limits.

`CODEX_REPLAY_STREAM_KEEPALIVE_SECONDS` defaults to 15 (range 1–60). While
buffered provider events arrive, the gateway periodically sends SSE comments
with no identifiers or client state. It cannot promise heartbeats during
silence from an upstream transport. Both settings require process restarts. The standard production Compose API
service forwards these two settings from its Compose environment or `.env`
file; custom deployments must include them in the API environment.

A valid output-limited response with a completed tool call still finalizes
and releases its original events. An incomplete replayable item is withheld
with `responses_codex_replay_item_incomplete` after actual usage finalization;
it receives no replay authorization. A disconnect during delivery after
commit never charges or finalizes the same request again.

This requires no schema migration, key rotation, or client-profile pin change.
It prevents new orphaned client history. It cannot reconstruct references
already missing from older failed streams: rewind that session before the
failed turn, or transfer a summary into a fresh conversation. Do not authorize
unknown history or manufacture replay rows as a recovery shortcut.

### Output token clipping and reservation

Chat `max_tokens`/`max_completion_tokens`, Responses `max_output_tokens`, and
numeric Realtime `session.max_output_tokens` follow one rule: preserve a valid
positive requested value below the applicable maximum, otherwise clip it down
to that maximum. Omitted controls (and null where supported) use the configured endpoint or route
default, capped at the maximum. The output component of accounting reservation
is exactly this effective forwarded budget. For Chat `n > 1`, reserve that
budget for each choice, in addition to estimated input.

Both Chat aliases are independently validated; conflicting original values
remain errors even if both would clip to the same number. Non-positive,
non-integer and boolean values remain invalid; Realtime `"inf"` remains
unsupported. Codex create uses the lower of route and operator output maxima.
Codex and ordinary compact reserve their own configured compact default,
capped at the applicable maximum, and never add an unsupported output field
upstream. Existing configured defaults and maxima do not change in this update.

This policy does not enlarge a backend context window. A legitimately injected
default can still exceed the remaining backend capacity; configure client
compaction and defaults together as described in [Qwen tuning](codex-tuning-qwen.md).
