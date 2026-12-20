"""Runtime configuration for the SLAIF API Gateway."""

from __future__ import annotations

import base64
import os
import re
from decimal import Decimal
from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_MIN_PRODUCTION_SECRET_LENGTH = 32
_MIN_PROVIDER_SECRET_LENGTH = 20
_ONE_TIME_SECRET_KEY_BYTES = 32
CLIENT_GATEWAY_KEY_ENV_VAR = "OPENAI_API_KEY"
_GATEWAY_PREFIX_PATTERN = re.compile(r"^sk-[a-z0-9-]+-$")
_PLACEHOLDER_SECRET_SUBSTRINGS = (
    "change-me",
    "changeme",
    "placeholder",
    "example",
    "dummy",
)


def validate_local_coding_secret(value: str, label: str) -> bytes:
    if not isinstance(value, str):
        raise TypeError(f"Local Coding {label} secret is invalid")
    try:
        encoded = value.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError(f"Local Coding {label} secret is invalid") from exc
    if not 32 <= len(encoded) <= 4096 or any(not 0x21 <= byte <= 0x7E for byte in encoded):
        raise ValueError(f"Local Coding {label} secret is invalid")
    return encoded


_validate_local_coding_secret = validate_local_coding_secret
_SUPPORTED_CHAT_AUDIO_INPUT_FORMATS = frozenset({"wav", "mp3"})
_SUPPORTED_CHAT_AUDIO_OUTPUT_FORMATS = frozenset({"wav", "aac", "mp3", "flac", "opus", "pcm16"})
_SUPPORTED_CHAT_AUDIO_OUTPUT_VOICES = frozenset(
    {
        "alloy",
        "ash",
        "ballad",
        "coral",
        "echo",
        "fable",
        "nova",
        "onyx",
        "sage",
        "shimmer",
        "marin",
        "cedar",
    }
)
_SUPPORTED_AUDIO_SPEECH_RESPONSE_FORMATS = frozenset({"mp3", "opus", "aac", "flac", "wav", "pcm"})
_SUPPORTED_AUDIO_SPEECH_VOICES = frozenset(
    {
        "alloy",
        "ash",
        "ballad",
        "coral",
        "echo",
        "fable",
        "nova",
        "onyx",
        "sage",
        "shimmer",
        "verse",
        "marin",
        "cedar",
    }
)
_SUPPORTED_AUDIO_UPLOAD_EXTENSIONS = frozenset(
    {".flac", ".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".ogg", ".wav", ".webm"}
)
_SUPPORTED_AUDIO_UPLOAD_MIME_TYPES = frozenset(
    {
        "audio/flac",
        "audio/m4a",
        "audio/mp3",
        "audio/mp4",
        "audio/mpeg",
        "audio/mpga",
        "audio/ogg",
        "audio/wav",
        "audio/webm",
        "application/octet-stream",
        "video/mp4",
    }
)
_SUPPORTED_AUDIO_TRANSCRIPTION_RESPONSE_FORMATS = frozenset(
    {"json", "text", "srt", "verbose_json", "vtt"}
)
_SUPPORTED_AUDIO_TRANSLATION_RESPONSE_FORMATS = frozenset(
    {"json", "text", "srt", "verbose_json", "vtt"}
)
_SUPPORTED_AUDIO_TRANSCRIPTION_INCLUDE_VALUES = frozenset({"logprobs"})
_SUPPORTED_AUDIO_TIMESTAMP_GRANULARITIES = frozenset({"word", "segment"})
_SUPPORTED_EMBEDDINGS_ENCODING_FORMATS = frozenset({"float", "base64"})
_SUPPORTED_REALTIME_AUDIO_FORMAT_TYPES = frozenset({"audio/pcm", "audio/pcmu", "audio/pcma"})
_SUPPORTED_REALTIME_AUDIO_VOICES = frozenset(
    {"alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse", "marin", "cedar"}
)


class Settings(BaseSettings):
    """Environment-backed application settings."""

    APP_ENV: str = "development"
    APP_BASE_URL: str = "http://localhost:8000"
    PUBLIC_BASE_URL: str = "http://localhost:8000/v1"

    DATABASE_URL: str | None = None
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 10
    DATABASE_POOL_TIMEOUT_SECONDS: float = 30
    DATABASE_POOL_RECYCLE_SECONDS: int = 1800
    DATABASE_POOL_PRE_PING: bool = True
    DATABASE_CONNECT_TIMEOUT_SECONDS: float = 10
    DATABASE_STATEMENT_TIMEOUT_MS: int | None = None
    REDIS_URL: str | None = None
    CELERY_BROKER_URL: str | None = None
    CELERY_RESULT_BACKEND: str | None = None
    ENABLE_REDIS_RATE_LIMITS: bool = False
    REDIS_CONNECT_TIMEOUT_SECONDS: float = 2
    REDIS_SOCKET_TIMEOUT_SECONDS: float = 2
    DEFAULT_RATE_LIMIT_REQUESTS_PER_MINUTE: int | None = None
    DEFAULT_RATE_LIMIT_TOKENS_PER_MINUTE: int | None = None
    DEFAULT_RATE_LIMIT_CONCURRENT_REQUESTS: int | None = None
    RATE_LIMIT_FAIL_CLOSED: bool | None = None
    RATE_LIMIT_CONCURRENCY_TTL_SECONDS: int = 300
    RATE_LIMIT_CONCURRENCY_HEARTBEAT_SECONDS: int = 30
    RATE_LIMIT_CONCURRENCY_TTL_GRACE_SECONDS: int = 30
    # Lazy (waiting) throttling: opt-in per-key delayed admission for
    # temporary rate-limit denials on Chat Completions and Responses.
    # Operator ceilings for per-key policies; the deployment-wide cap bounds
    # total simultaneous waiting requests across all keys.
    LAZY_THROTTLING_MAX_WAIT_SECONDS: int = 120
    LAZY_THROTTLING_MAX_WAITING_PER_KEY: int = 16
    LAZY_THROTTLING_MAX_WAITING_TOTAL: int = 256
    LAZY_THROTTLING_WAITING_LEASE_TTL_SECONDS: int = 300

    # Admin GUI catalog refresh (G15 / 217-a): default OFF. When enabled,
    # the operator must explicitly configure an operator-owned run root and
    # the path of the EXISTING 0600 seal key (both outside the repository
    # and database, mounted for the API and worker). The GUI opens the
    # existing root and key only: it never creates or replaces the seal
    # key, repairs permissions, or chooses paths. The bounded custody
    # limits below are enforced under concurrent requests/workers:
    # active background jobs, retained runs, total run-tree bytes, and the
    # read-only work time budget. See docs/configuration.md.
    CATALOG_REFRESH_GUI_ENABLED: bool = False
    CATALOG_REFRESH_ROOT: str | None = None
    CATALOG_REFRESH_SEAL_KEY: str | None = None
    CATALOG_REFRESH_MAX_ACTIVE_JOBS: int = 1
    CATALOG_REFRESH_MAX_RETAINED_RUNS: int = 20
    CATALOG_REFRESH_MAX_TOTAL_BYTES: int = 1024 * 1024 * 1024  # 1 GiB
    CATALOG_REFRESH_READ_ONLY_TIMEOUT_SECONDS: int = 300
    # Opt-in isolated semantic research for GUI collect (G15): the finite
    # operator-configured EXISTING isolated runner. The browser only sees a
    # bounded enable choice (available when fully configured); the
    # executable, HTTPS endpoint, model, and credential-ENV-NAME come from
    # deployment settings, never from the browser. Unset = research stays
    # NOT_RUN for GUI collect.
    CATALOG_REFRESH_RESEARCH_CLI_BIN: str | None = None
    CATALOG_REFRESH_RESEARCH_ENDPOINT: str | None = None
    CATALOG_REFRESH_RESEARCH_MODEL: str | None = None
    CATALOG_REFRESH_RESEARCH_AUTH_ENV: str | None = None
    CATALOG_REFRESH_RESEARCH_TIMEOUT_SECONDS: int = 120

    ACTIVE_HMAC_KEY_VERSION: str = "1"
    TOKEN_HMAC_SECRET_V1: str | None = None
    TOKEN_HMAC_SECRET: str | None = None
    ADMIN_SESSION_SECRET: str | None = None

    LOCAL_CODING_SIGNING_KEY_VERSION: str = "1"
    LOCAL_CODING_SIGNING_SECRET_V1: str | None = None
    LOCAL_CODING_IDENTITY_KEY_VERSION: str = "1"
    LOCAL_CODING_IDENTITY_DERIVATION_SECRET_V1: str | None = None

    ONE_TIME_SECRET_ENCRYPTION_KEY: str | None = None
    ONE_TIME_SECRET_KEY_VERSION: str = "v1"

    OPENAI_UPSTREAM_API_KEY: str | None = None
    OPENROUTER_API_KEY: str | None = None
    OPENAI_ADMIN_DISCOVERY_API_KEY: str | None = None
    OPENAI_ASSISTED_CATALOG_MODEL: str = "gpt-5.5"

    ENABLE_OPENAI_PROVIDER: bool = True
    ENABLE_OPENROUTER_PROVIDER: bool = True
    ENABLE_ADMIN_DASHBOARD: bool = True
    # Optional operator appearance overrides (187-a). Unset or blank means
    # disabled: the packaged identity stands on every browser surface. When
    # set, this read-only directory supplies the fixed branding slots
    # (style.css, logo, logo-compact, favicon, hero); see docs/branding.md.
    SLAIF_BRANDING_DIR: str = ""
    ADMIN_SESSION_COOKIE_NAME: str = "slaif_admin_session"
    ADMIN_SESSION_COOKIE_SECURE: bool | None = None
    ADMIN_SESSION_COOKIE_HTTPONLY: bool = True
    ADMIN_SESSION_COOKIE_SAMESITE: str = "lax"
    ADMIN_SESSION_TTL_SECONDS: int = 28800
    ADMIN_LOGIN_CSRF_COOKIE_NAME: str = "slaif_admin_login_csrf"
    ADMIN_CSRF_TTL_SECONDS: int = 1800
    ADMIN_LOGIN_RATE_LIMIT_ENABLED: bool = True
    ADMIN_LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    ADMIN_LOGIN_WINDOW_SECONDS: int = 900
    ADMIN_LOGIN_LOCKOUT_SECONDS: int = 900
    ENABLE_EMAIL_DELIVERY: bool = False
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 1025
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM: str | None = None
    SMTP_USE_TLS: bool = False
    SMTP_STARTTLS: bool = False
    SMTP_TIMEOUT_SECONDS: float = 10
    EMAIL_KEY_SECRET_MAX_AGE_SECONDS: int = 86400
    ENABLE_SCHEDULED_RECONCILIATION: bool = False
    RECONCILIATION_DRY_RUN: bool = True
    RECONCILIATION_INTERVAL_SECONDS: int = 300
    RECONCILIATION_EXPIRED_RESERVATION_LIMIT: int = 100
    RECONCILIATION_PROVIDER_COMPLETED_LIMIT: int = 100
    RECONCILIATION_EXTERNAL_TOOL_HOLD_LIMIT: int = 100
    RECONCILIATION_EXPIRED_RESERVATION_OLDER_THAN_SECONDS: int = 0
    RECONCILIATION_PROVIDER_COMPLETED_OLDER_THAN_SECONDS: int = 0
    RECONCILIATION_AUTO_EXECUTE_EXPIRED_RESERVATIONS: bool = False
    RECONCILIATION_AUTO_EXECUTE_PROVIDER_COMPLETED: bool = False
    ENABLE_RECONCILIATION_ALERTS: bool = False
    RECONCILIATION_ALERT_WEBHOOK_URL: str | None = None
    RECONCILIATION_ALERT_WEBHOOK_TIMEOUT_SECONDS: float = 10
    RECONCILIATION_ALERT_MIN_EXPIRED_RESERVATIONS: int = 1
    RECONCILIATION_ALERT_MIN_PROVIDER_COMPLETED: int = 1
    RECONCILIATION_ALERT_MIN_EXTERNAL_TOOL_HOLDS: int = 1
    RECONCILIATION_ALERT_INCLUDE_IDS: bool = False
    PRICING_IMPORT_MAX_BYTES: int = 1048576
    PRICING_IMPORT_MAX_ROWS: int = 1000
    ROUTE_IMPORT_MAX_BYTES: int = 1048576
    ROUTE_IMPORT_MAX_ROWS: int = 1000
    FX_IMPORT_MAX_BYTES: int = 1048576
    FX_IMPORT_MAX_ROWS: int = 1000
    KEY_IMPORT_MAX_BYTES: int = 1048576
    KEY_IMPORT_MAX_ROWS: int = 1000
    ADMIN_USAGE_EXPORT_MAX_ROWS: int = 10000
    ADMIN_AUDIT_EXPORT_MAX_ROWS: int = 10000
    ENABLE_METRICS: bool = True
    METRICS_REQUIRE_AUTH: bool | None = None
    METRICS_PUBLIC_IN_PRODUCTION: bool = False
    METRICS_ALLOWED_IPS: str | None = None
    READYZ_INCLUDE_DETAILS: bool | None = None
    REQUEST_ID_HEADER: str = "X-Request-ID"
    LOG_LEVEL: str = "INFO"
    STRUCTURED_LOGS: bool = True
    GATEWAY_KEY_PREFIX: str = "sk-slaif-"
    GATEWAY_KEY_ACCEPTED_PREFIXES: str | None = None
    DEFAULT_MAX_OUTPUT_TOKENS: int = 1024
    HARD_MAX_OUTPUT_TOKENS: int = 4096
    HARD_MAX_INPUT_TOKENS: int = 128000
    CODEX_ABSOLUTE_MAX_INPUT_TOKENS: int = 1050000
    CODEX_ABSOLUTE_MAX_OUTPUT_TOKENS: int = 128000
    CODEX_REPLAY_REFERENCE_TTL_SECONDS: int = Field(default=31536000, ge=1, le=31536000)
    CODEX_REPLAY_STREAM_BUFFER_MAX_BYTES: int = Field(
        default=67108864, ge=1024, le=268435456,
    )
    CODEX_REPLAY_STREAM_KEEPALIVE_SECONDS: int = Field(default=15, ge=1, le=60)
    # Operator-only Codex 0.162 compatibility profile DATA file override.
    # Empty uses the packaged default profile.  When set, the file is
    # validated exactly once at process bootstrap and any failure refuses
    # startup (no silent fallback).  Requests can never select a profile.
    CODEX_COMPATIBILITY_PROFILE_FILE: str = ""
    # Operator-only, data-only upstream translation profiles, loaded at startup.
    UPSTREAM_LLM_PROFILES_FILE: str = ""
    CHAT_MAX_CHOICES_PER_REQUEST: int = 4
    CHAT_MAX_MESSAGES_PER_REQUEST: int = 128
    CHAT_MAX_MESSAGE_CONTENT_BYTES: int = 262144
    # Optional bounded generation-option rules, scoped to exact generic providers.
    CHAT_COMPLETION_EXTENSIONS_JSON: str = ""
    CHAT_MAX_TEXT_PARTS_PER_MESSAGE: int = 64
    CHAT_MAX_VIDEOS_PER_REQUEST: int = 1
    CHAT_MAX_VIDEO_DATA_URL_BYTES: int = 10485760
    CHAT_MAX_IMAGES_PER_REQUEST: int = 8
    CHAT_MAX_IMAGES_PER_MESSAGE: int = 4
    CHAT_MAX_IMAGE_URL_BYTES: int = 4096
    CHAT_MAX_IMAGE_DATA_URL_BYTES: int = 10485760
    CHAT_ALLOW_IMAGE_DATA_URLS: bool = True
    CHAT_ALLOW_REMOTE_IMAGE_URLS: bool = True
    CHAT_MAX_FILES_PER_REQUEST: int = 4
    CHAT_MAX_FILES_PER_MESSAGE: int = 2
    CHAT_MAX_FILE_DATA_BYTES: int = 10485760
    CHAT_MAX_FILE_NAME_BYTES: int = 255
    CHAT_ALLOW_FILE_DATA_URLS: bool = False
    CHAT_ALLOW_FILE_IDS: bool = False
    CHAT_ALLOWED_FILE_MIME_TYPES: str = (
        "application/pdf,text/plain,text/markdown,text/csv,application/json"
    )
    CHAT_ALLOWED_FILE_EXTENSIONS: str = ".pdf,.txt,.md,.csv,.json"
    CHAT_MAX_AUDIO_INPUTS_PER_REQUEST: int = 4
    CHAT_MAX_AUDIO_INPUTS_PER_MESSAGE: int = 2
    CHAT_MAX_AUDIO_INPUT_DATA_BYTES: int = 10485760
    CHAT_ALLOWED_AUDIO_INPUT_FORMATS: str = "wav,mp3"
    CHAT_ALLOW_AUDIO_INPUT_DATA_URLS: bool = False
    CHAT_ALLOWED_AUDIO_OUTPUT_FORMATS: str = "wav,aac,mp3,flac,opus,pcm16"
    CHAT_ALLOWED_AUDIO_OUTPUT_VOICES: str = (
        "alloy,ash,ballad,coral,echo,fable,nova,onyx,sage,shimmer,marin,cedar"
    )
    CHAT_ALLOW_CUSTOM_AUDIO_OUTPUT_VOICES: bool = False
    CHAT_ALLOW_STREAMING_AUDIO_OUTPUT: bool = False
    CHAT_ALLOW_AUDIO_OUTPUT_WITH_N_CHOICES: bool = False
    AUDIO_SPEECH_ALLOWED_MODELS: str = "tts-1,tts-1-hd,gpt-4o-mini-tts,gpt-4o-mini-tts-2025-12-15"
    AUDIO_SPEECH_ALLOWED_RESPONSE_FORMATS: str = "mp3,opus,aac,flac,wav,pcm"
    AUDIO_SPEECH_ALLOWED_VOICES: str = (
        "alloy,ash,ballad,coral,echo,fable,nova,onyx,sage,shimmer,verse,marin,cedar"
    )
    AUDIO_SPEECH_MAX_INPUT_CHARS: int = 4096
    AUDIO_SPEECH_MAX_INSTRUCTIONS_BYTES: int = 8192
    AUDIO_TRANSCRIPTION_ALLOWED_MODELS: str = "gpt-4o-transcribe,gpt-4o-mini-transcribe,gpt-4o-mini-transcribe-2025-12-15,whisper-1,gpt-4o-transcribe-diarize"
    AUDIO_TRANSLATION_ALLOWED_MODELS: str = "whisper-1"
    AUDIO_UPLOAD_MAX_FILE_BYTES: int = 26214400
    AUDIO_UPLOAD_ALLOWED_EXTENSIONS: str = ".flac,.mp3,.mp4,.mpeg,.mpga,.m4a,.ogg,.wav,.webm"
    AUDIO_UPLOAD_ALLOWED_MIME_TYPES: str = "audio/flac,audio/m4a,audio/mp3,audio/mp4,audio/mpeg,audio/mpga,audio/ogg,audio/wav,audio/webm,application/octet-stream,video/mp4"
    AUDIO_UPLOAD_MAX_FILENAME_BYTES: int = 255
    AUDIO_TRANSCRIPTION_ALLOWED_RESPONSE_FORMATS: str = "json,text,srt,verbose_json,vtt"
    AUDIO_TRANSLATION_ALLOWED_RESPONSE_FORMATS: str = "json,text,srt,verbose_json,vtt"
    AUDIO_TRANSCRIPTION_ALLOWED_INCLUDE_VALUES: str = "logprobs"
    AUDIO_ALLOWED_TIMESTAMP_GRANULARITIES: str = "word,segment"
    AUDIO_TRANSCRIPTION_MAX_PROMPT_BYTES: int = 8192
    AUDIO_TRANSLATION_MAX_PROMPT_BYTES: int = 8192
    EMBEDDINGS_MAX_INPUT_ITEMS: int = 128
    EMBEDDINGS_MAX_TEXT_ITEM_BYTES: int = 262144
    EMBEDDINGS_MAX_TOTAL_INPUT_BYTES: int = 1048576
    EMBEDDINGS_MAX_TOKEN_ARRAY_LENGTH: int = 32768
    EMBEDDINGS_MAX_TOTAL_ESTIMATED_TOKENS: int = 262144
    EMBEDDINGS_MAX_DIMENSIONS: int = 3072
    EMBEDDINGS_MAX_USER_BYTES: int = 1024
    REALTIME_ALLOWED_AUDIO_FORMAT_TYPES: str = "audio/pcm,audio/pcmu,audio/pcma"
    REALTIME_ALLOWED_VOICES: str = "alloy,ash,ballad,coral,echo,sage,shimmer,verse,marin,cedar"
    REALTIME_PCM_AUDIO_RATE: int = 24000
    REALTIME_CLIENT_SECRET_MIN_TTL_SECONDS: int = 10
    REALTIME_CLIENT_SECRET_DEFAULT_TTL_SECONDS: int = 600
    REALTIME_CLIENT_SECRET_MAX_TTL_SECONDS: int = 7200
    REALTIME_MAX_INSTRUCTIONS_BYTES: int = 8192
    REALTIME_DEFAULT_MAX_OUTPUT_TOKENS: int = 1024
    REALTIME_MAX_OUTPUT_TOKENS: int = 4096
    CHAT_MAX_TOOLS_PER_REQUEST: int = 64
    CHAT_MAX_CUSTOM_TOOLS_PER_REQUEST: int = 16
    CHAT_MAX_FUNCTIONS_PER_REQUEST: int = 64
    CHAT_MAX_SINGLE_TOOL_SCHEMA_BYTES: int = 65536
    CHAT_MAX_TOTAL_TOOL_SCHEMA_BYTES: int = 262144
    CHAT_MAX_CUSTOM_TOOL_FORMAT_BYTES: int = 65536
    CHAT_MAX_CUSTOM_TOOL_GRAMMAR_BYTES: int = 32768
    CHAT_MAX_RESPONSE_FORMAT_SCHEMA_BYTES: int = 65536
    CHAT_MAX_METADATA_BYTES: int = 16384
    CHAT_MAX_METADATA_KEYS: int = 32
    CHAT_MAX_STOP_SEQUENCES: int = 4
    CHAT_MAX_STOP_SEQUENCE_BYTES: int = 1024
    CHAT_MAX_USER_FIELD_BYTES: int = 1024
    CHAT_MAX_PREDICTION_BYTES: int = 65536
    CHAT_MAX_STREAM_OPTIONS_BYTES: int = 8192
    CHAT_MAX_LOGIT_BIAS_BYTES: int = 16384
    CHAT_MAX_TOOL_NAME_BYTES: int = 128
    CHAT_MAX_TOOL_DESCRIPTION_BYTES: int = 4096
    CHAT_MAX_CUSTOM_TOOL_NAME_BYTES: int = 128
    CHAT_MAX_CUSTOM_TOOL_DESCRIPTION_BYTES: int = 4096
    CHAT_MAX_METADATA_KEY_BYTES: int = 128
    CHAT_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER: Decimal = Decimal("1.15")
    CHAT_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR: Decimal = Decimal("1000000")
    CHAT_STREAMING_LIVE_BURN_MAX_ABS_TOKEN_MARGIN: int = 1000000000
    RESPONSES_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER: Decimal = Decimal("1.15")
    RESPONSES_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR: Decimal = Decimal("1000000")
    RESPONSES_STREAMING_LIVE_BURN_MAX_ABS_TOKEN_MARGIN: int = 1000000000
    RESPONSES_MAX_INPUT_TEXT_BYTES: int = 262144
    RESPONSES_MAX_INPUT_ITEMS: int = 128
    RESPONSES_MAX_INPUT_ITEM_TEXT_BYTES: int = 262144
    RESPONSES_MAX_TOTAL_INPUT_TEXT_BYTES: int = 1048576
    RESPONSES_MAX_TEXT_CONTENT_PARTS_PER_ITEM: int = 64
    RESPONSES_MAX_INSTRUCTIONS_BYTES: int = 65536
    RESPONSES_MAX_METADATA_BYTES: int = 16384
    RESPONSES_MAX_METADATA_KEYS: int = 32
    RESPONSES_MAX_STREAM_OPTIONS_BYTES: int = 8192
    RESPONSES_MAX_TEXT_FORMAT_BYTES: int = 65536
    RESPONSES_MAX_JSON_SCHEMA_BYTES: int = 65536
    RESPONSES_MAX_TEXT_FORMAT_NAME_BYTES: int = 64
    RESPONSES_MAX_TEXT_FORMAT_DESCRIPTION_BYTES: int = 4096
    RESPONSES_MAX_TOOLS_PER_REQUEST: int = 64
    RESPONSES_MAX_FUNCTION_TOOLS_PER_REQUEST: int = 64
    RESPONSES_MAX_CUSTOM_TOOLS_PER_REQUEST: int = 64
    RESPONSES_MAX_FUNCTION_TOOL_NAME_BYTES: int = 128
    RESPONSES_MAX_FUNCTION_TOOL_DESCRIPTION_BYTES: int = 4096
    RESPONSES_MAX_SINGLE_FUNCTION_TOOL_SCHEMA_BYTES: int = 65536
    RESPONSES_MAX_TOTAL_FUNCTION_TOOL_SCHEMA_BYTES: int = 262144
    RESPONSES_MAX_FUNCTION_CALL_OUTPUT_BYTES: int = 262144
    RESPONSES_MAX_CUSTOM_TOOL_NAME_BYTES: int = 128
    RESPONSES_MAX_CUSTOM_TOOL_DESCRIPTION_BYTES: int = 4096
    RESPONSES_MAX_CUSTOM_TOOL_FORMAT_DEFINITION_BYTES: int = 65536
    RESPONSES_MAX_TOTAL_CUSTOM_TOOL_FORMAT_BYTES: int = 262144
    RESPONSES_MAX_CUSTOM_TOOL_CALL_OUTPUT_BYTES: int = 262144
    # Zero delegates image-count acceptance to the upstream model. Byte and
    # token budgets remain independently enforced.
    RESPONSES_MAX_IMAGE_PARTS_PER_REQUEST: int = 0
    RESPONSES_MAX_IMAGE_URL_BYTES: int = 4096
    RESPONSES_MAX_IMAGE_DATA_URL_BYTES: int = 20971520
    RESPONSES_MAX_TOTAL_IMAGE_DATA_URL_BYTES: int = 41943040
    RESPONSES_ALLOWED_IMAGE_MIME_TYPES: str = "image/png,image/jpeg,image/webp,image/gif"
    RESPONSES_MAX_FILE_PARTS_PER_REQUEST: int = 8
    RESPONSES_MAX_FILE_URL_BYTES: int = 4096
    RESPONSES_MAX_FILE_DATA_URL_BYTES: int = 26214400
    RESPONSES_MAX_TOTAL_FILE_DATA_URL_BYTES: int = 52428800
    RESPONSES_MAX_FILE_NAME_BYTES: int = 255
    RESPONSES_MAX_PREVIOUS_RESPONSE_ID_BYTES: int = 256
    RESPONSES_MAX_CONVERSATION_ID_BYTES: int = 256
    RESPONSES_COMPACT_DEFAULT_MAX_OUTPUT_TOKENS: int = 12000
    RESPONSES_COMPACT_HARD_MAX_OUTPUT_TOKENS: int = 24000
    RESPONSES_ALLOWED_FILE_MIME_TYPES: str = (
        "application/pdf,text/plain,text/markdown,text/csv,application/json,"
        "text/html,text/xml,application/xml"
    )
    RESPONSES_ALLOWED_FILE_EXTENSIONS: str = ".pdf,.txt,.md,.csv,.json,.html,.xml"
    CALIBRATION_KEYS_ENABLED: bool = True
    TRUSTED_CALIBRATION_MAX_REQUESTS: int = 10
    TRUSTED_CALIBRATION_MAX_VALID_DAYS: int = 7
    TRUSTED_CALIBRATION_ALLOW_UNKNOWN_HOSTED_TOOLS: bool = True
    TRUSTED_CALIBRATION_ALLOW_EXTERNAL_AUTHORITY: bool = False
    EXTERNAL_TOOL_MAX_DISTINCT_CAPABILITIES: int = 16
    EXTERNAL_TOOL_MAX_APPROVED_DESTINATIONS: int = 8
    EXTERNAL_TOOL_MAX_PROVIDER_TOOL_DECLARATIONS_PER_REQUEST: int = 16
    EXTERNAL_TOOL_MAX_PROVIDER_TOOL_CALLS_PER_REQUEST: int = 16

    OIDC_ENABLED: bool = False
    OIDC_ISSUER_URL: str = ""
    OIDC_CLIENT_ID: str = ""
    OIDC_CLIENT_SECRET: str = ""  # env-sourced, never stored in DB
    OIDC_REDIRECT_URI: str = ""
    OIDC_SCOPES: str = "openid profile email"
    LOCAL_ADMIN_FALLBACK: bool = True

    # --- Operator-controlled full incoming-request capture (default OFF) ----
    # An explicit, opt-in, finite, expiring diagnostic facility. Enable +
    # directory + revision provenance are process-restart settings; arm/status/
    # stop operate on a shared local manifest and need no restart. Reading a
    # setting alone never creates a capture window. Requires an absolute
    # operator-owned 0700 directory outside the repo/DB; see the runbook.
    # Optional operator-owned profile directory; empty uses bundled JSON presets.
    # Profile edits require API worker restart.
    COMPLETION_SERVICE_PROFILE_DIR: str = ""
    REQUEST_CAPTURE_ENABLED: bool = False
    REQUEST_CAPTURE_DIR: str = ""
    # Body capture budget. Default 10 MiB, independent of the larger Nginx
    # API transport allowance. Larger captures need explicit operator budgets;
    # exceeding a capture budget never rejects the original request.
    # Base64/metadata overhead is accounted separately in the store.
    REQUEST_CAPTURE_BODY_BUDGET_BYTES: int = 10485760
    # Total on-disk storage budget for the whole capture root (all sessions).
    # Must be at least the per-capture budget to allow one full-body capture.
    REQUEST_CAPTURE_TOTAL_STORAGE_BYTES: int = 20971520
    REQUEST_CAPTURE_MAX_COUNT: int = 100
    REQUEST_CAPTURE_MAX_TTL_SECONDS: int = 3600
    # Honest deployed-revision provenance: operator-declared (never guessed
    # from a checkout/main). Empty revision records as "unknown".
    REQUEST_CAPTURE_DEPLOYED_REVISION: str = ""
    REQUEST_CAPTURE_REVISION_PROVENANCE: str = "operator-unspecified"
    # Empty resolves the installed package version; set to override.
    REQUEST_CAPTURE_APP_VERSION: str = ""

    # -- content-free request-failure diagnostics (default OFF) ------------
    # Startup configuration: changing any of these requires restarting the
    # API workers.  Defaults do not persist new diagnostic records; disabling
    # recording never prevents reading/cleaning retained records.
    REQUEST_DIAGNOSTICS_ENABLED: bool = False
    # Retention window for retained diagnostics: 1s .. 30d.
    REQUEST_DIAGNOSTICS_RETENTION_SECONDS: int = 604800
    # Hard retained-record cap enforced under concurrent writers: 1 .. 100000.
    REQUEST_DIAGNOSTICS_MAX_RECORDS: int = 10000
    # Bounded best-effort write timeout: 10 .. 1000 ms.
    REQUEST_DIAGNOSTICS_WRITE_TIMEOUT_MS: int = 100

    # -- private demo snapshot worker (objective 221; default OFF) -------
    # Worker-only pg_dump/pg_restore custody path for the fake-admin demo.
    # Reading a setting alone never creates a snapshot or any copy. Every
    # field must be explicitly configured to run; the normal API image and
    # default deployment have no PostgreSQL client tooling and no demo
    # access. See docs/demo-admin.md (Demo Snapshot Worker) and
    # docs/configuration.md.
    DEMO_SNAPSHOT_ENABLED: bool = False
    # Live business PostgreSQL the snapshot reads (SELECT-only source role).
    DEMO_SNAPSHOT_SOURCE_HOST: str = ""
    DEMO_SNAPSHOT_SOURCE_PORT: int = 5432
    DEMO_SNAPSHOT_SOURCE_DATABASE: str = ""
    DEMO_SNAPSHOT_SOURCE_USER: str = ""
    # Separate demo PostgreSQL service that receives the unique raw copy.
    DEMO_SNAPSHOT_TARGET_HOST: str = ""
    DEMO_SNAPSHOT_TARGET_PORT: int = 5432
    DEMO_SNAPSHOT_TARGET_USER: str = ""
    # Objective 224-d: closed-name identifier of the operator-created STATIC
    # target-copy reader login role (its own password, owned by the operator;
    # nothing here creates roles or grants). The snapshot worker needs ONLY
    # this name to grant that role access to ONE fully verified disposable
    # copy after the combined 222+223 proof; the demo web process receives
    # the reader role's connection separately (DEMO_WEB_COPY_* environment,
    # standalone app only). Default empty: the worker fails closed (no
    # grant, no publication) when missing or malformed.
    DEMO_SNAPSHOT_TARGET_READER_ROLE: str = ""
    # Restrictive secret file (0600) read by the PG client tools. Passwords
    # are never passed via argv or rendered to logs/output.
    DEMO_SNAPSHOT_PGPASSFILE: str = ""
    # Operator-owned 0700 custody directory OUTSIDE the repo and databases.
    DEMO_SNAPSHOT_CUSTODY_DIR: str = ""
    # Hard per-job export byte cap; the dump is killed before a complete
    # claim can exceed it.
    DEMO_SNAPSHOT_MAX_EXPORT_BYTES: int = 268435456
    # Hard per-job elapsed-time cap covering create, dump and restore.
    DEMO_SNAPSHOT_MAX_ELAPSED_SECONDS: int = 300
    # Retention window for RAW_UNVERIFIED copies before expiry cleanup.
    DEMO_SNAPSHOT_RETENTION_SECONDS: int = 3600
    # Finite copy budget enforced on every run (oldest first).
    DEMO_SNAPSHOT_MAX_COPIES: int = 4
    # Sanitizer admission remains finite; deployments may size these for
    # their full snapshot without changing the shipped defaults.
    DEMO_SNAPSHOT_MAX_ROWS_PER_TABLE: int = Field(default=100_000, ge=1, le=5_000_000)
    DEMO_SNAPSHOT_MAX_TOTAL_ROWS: int = Field(default=500_000, ge=1, le=20_000_000)
    # Objective 223: bounded file-backed capture of admin-visible
    # file sources for one private snapshot. These finite caps guard the
    # in-memory capture phase; per-file acceptance still uses the
    # product's own per-kind bounds. Default OFF with the snapshot worker.
    # Hard per-file byte cap for one configured source file.
    DEMO_SNAPSHOT_FILES_MAX_FILE_BYTES: int = 33554432
    # Hard aggregate byte cap for the whole file capture of one job.
    # Default 128 MiB: the demo worker is a bounded sidecar for SME
    # deployments; raw source bytes are held in memory only per-file
    # during the capture->sanitize stream, and the aggregate bound keeps
    # a mis-sized custody from consuming unbounded worker memory.
    DEMO_SNAPSHOT_FILES_MAX_TOTAL_BYTES: int = 134217728
    # Hard elapsed-time cap covering capture, sanitization, writes and
    # the independent read-only verification for one job.
    DEMO_SNAPSHOT_FILES_MAX_ELAPSED_SECONDS: int = 300

    # -- private demo web worker control connection (objective 224-b; default OFF)
    # The per-login exact worker reaches the demo_control tables through its
    # OWN restricted worker-role credential, NEVER the owner DATABASE_URL.
    # The operator creates the role and applies the reviewed 224-a grant
    # matrix first (docs/demo-admin.md); nothing here creates roles.
    # Validation is feature-local in the 224-b worker config builder, so an
    # ordinary demo-disabled gateway never fails to start because of an
    # optional demo setting. The password is an operator-supplied
    # environment value and is never rendered to logs/output.
    DEMO_WEB_WORKER_CONTROL_HOST: str = ""
    DEMO_WEB_WORKER_CONTROL_PORT: int = 5432
    DEMO_WEB_WORKER_CONTROL_DATABASE: str = ""
    DEMO_WEB_WORKER_CONTROL_USER: str = ""
    DEMO_WEB_WORKER_CONTROL_PASSWORD: str = ""

    model_config = SettingsConfigDict(env_prefix="", case_sensitive=False)

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        """Enforce minimum secret requirements for production."""
        self._validate_gateway_key_prefix(self.GATEWAY_KEY_PREFIX)
        accepted_prefixes = self.get_gateway_key_accepted_prefixes()
        if self.get_gateway_key_prefix() not in accepted_prefixes:
            raise ValueError("GATEWAY_KEY_ACCEPTED_PREFIXES must include GATEWAY_KEY_PREFIX")

        if self.APP_ENV.lower() == "production":
            version = self.ACTIVE_HMAC_KEY_VERSION.strip()
            if not version:
                raise ValueError("ACTIVE_HMAC_KEY_VERSION is required when APP_ENV=production")

            active_secret = self.get_hmac_secret(version)
            self._validate_production_secret(
                f"TOKEN_HMAC_SECRET_V{version}",
                active_secret,
            )
            self._validate_production_secret("ADMIN_SESSION_SECRET", self.ADMIN_SESSION_SECRET)
            self._validate_required_encryption_key(
                "ONE_TIME_SECRET_ENCRYPTION_KEY",
                self.ONE_TIME_SECRET_ENCRYPTION_KEY,
            )
            self._validate_production_provider_secrets()
            self._validate_openai_api_key_boundary()

        if self.ONE_TIME_SECRET_ENCRYPTION_KEY:
            self._validate_encryption_key_shape(self.ONE_TIME_SECRET_ENCRYPTION_KEY)

        self._validate_request_caps()
        self._validate_calibration_settings()
        self.get_external_tool_operator_ceilings()
        self._validate_request_id_header()
        self._validate_request_diagnostics_settings()
        self._validate_local_coding_secret_settings()
        self._validate_database_settings()
        self._validate_redis_rate_limit_settings()
        self._validate_admin_session_settings()
        self._validate_email_settings()
        self._validate_reconciliation_settings()
        self._validate_catalog_refresh_settings()
        return self

    def _validate_catalog_refresh_settings(self) -> None:
        """G15 (217-a): bounded, finite catalog-refresh custody settings.

        Only the NUMERIC custody bounds are validated here (finite ranges
        with documented tuning, docs/configuration.md). An enabled-but-
        INCOMPLETE setup (missing root or seal key paths) is deliberately
        NOT a deployment error: the catalog setup inspector reports a
        useful authenticated unavailable/setup-help state, catalog actions
        fail closed with zero dispatch/network/mutation, and every
        unrelated app route stays usable. Missing/unsafe custody or key
        configuration is handled at the setup inspector/action gates,
        which only open EXISTING properly-owned custody and key material.
        """
        if not 1 <= self.CATALOG_REFRESH_MAX_ACTIVE_JOBS <= 16:
            raise ValueError(
                "CATALOG_REFRESH_MAX_ACTIVE_JOBS must be between 1 and 16"
            )
        if not 1 <= self.CATALOG_REFRESH_MAX_RETAINED_RUNS <= 500:
            raise ValueError(
                "CATALOG_REFRESH_MAX_RETAINED_RUNS must be between 1 and 500"
            )
        _MiB = 1024 * 1024
        if not 64 * _MiB <= self.CATALOG_REFRESH_MAX_TOTAL_BYTES <= 1024 * 1024 * _MiB:
            raise ValueError(
                "CATALOG_REFRESH_MAX_TOTAL_BYTES must be between 64 MiB and 1 TiB"
            )
        if not 10 <= self.CATALOG_REFRESH_READ_ONLY_TIMEOUT_SECONDS <= 3600:
            raise ValueError(
                "CATALOG_REFRESH_READ_ONLY_TIMEOUT_SECONDS must be between "
                "10 and 3600"
            )
        # Feature-local setup rule (same as the custody root/key): an
        # INCOMPLETE or unsafe CATALOG_REFRESH_RESEARCH_* configuration is
        # NOT a deployment error - it must not take unrelated gateway/GUI
        # routes or deterministic catalog collection down. The research
        # setup inspector exposes research as unavailable with safe setup
        # guidance, and the research runner is only used (never an
        # unsandboxed fallback or call) once the FULL existing-runner
        # configuration is verified safe at USE time: HTTPS endpoint,
        # readable executable, credential-ENV-NAME present and non-empty,
        # and the finite 10..600 second timeout bound.

    def local_coding_signing_secret(self) -> bytes:
        """Return the dedicated active Local Coding signing secret."""
        version = self.LOCAL_CODING_SIGNING_KEY_VERSION.strip()
        if version != "1":
            raise ValueError("Local Coding signing key version is unsupported")
        value = self.LOCAL_CODING_SIGNING_SECRET_V1
        if not value:
            raise ValueError("Local Coding signing secret is unavailable")
        return _validate_local_coding_secret(value, "signing")

    def local_coding_identity_derivation_secret(self) -> bytes:
        """Return the dedicated active Local Coding identity derivation secret."""
        version = self.LOCAL_CODING_IDENTITY_KEY_VERSION.strip()
        if version != "1":
            raise ValueError("Local Coding identity key version is unsupported")
        value = self.LOCAL_CODING_IDENTITY_DERIVATION_SECRET_V1
        if not value:
            raise ValueError("Local Coding identity derivation secret is unavailable")
        return _validate_local_coding_secret(value, "identity derivation")

    def _validate_local_coding_secret_settings(self) -> None:
        if self.LOCAL_CODING_SIGNING_KEY_VERSION.strip() != "1":
            raise ValueError("LOCAL_CODING_SIGNING_KEY_VERSION must be 1")
        if self.LOCAL_CODING_IDENTITY_KEY_VERSION.strip() != "1":
            raise ValueError("LOCAL_CODING_IDENTITY_KEY_VERSION must be 1")
        signing = (
            validate_local_coding_secret(self.LOCAL_CODING_SIGNING_SECRET_V1, "signing")
            if self.LOCAL_CODING_SIGNING_SECRET_V1
            else None
        )
        derivation = (
            validate_local_coding_secret(
                self.LOCAL_CODING_IDENTITY_DERIVATION_SECRET_V1,
                "identity derivation",
            )
            if self.LOCAL_CODING_IDENTITY_DERIVATION_SECRET_V1
            else None
        )
        forbidden = {
            value
            for value in (
                self.TOKEN_HMAC_SECRET_V1,
                self.TOKEN_HMAC_SECRET,
                self.ADMIN_SESSION_SECRET,
                self.ONE_TIME_SECRET_ENCRYPTION_KEY,
                self.OPENAI_UPSTREAM_API_KEY,
                self.OPENROUTER_API_KEY,
            )
            if value
        }
        if signing is not None and signing.decode("ascii") in forbidden:
            raise ValueError("Local Coding signing secret must be separate")
        if derivation is not None and derivation.decode("ascii") in forbidden:
            raise ValueError("Local Coding identity derivation secret must be separate")
        if signing is not None and derivation is not None and signing == derivation:
            raise ValueError("Local Coding signing and identity secrets must be separate")

    def get_external_tool_operator_ceilings(self):
        """Return validated external-tool ceilings without enabling runtime tools."""
        from slaif_gateway.services.external_tool_policy_contract import (
            build_external_tool_operator_ceilings,
        )

        return build_external_tool_operator_ceilings(
            max_distinct_capabilities=self.EXTERNAL_TOOL_MAX_DISTINCT_CAPABILITIES,
            max_approved_destinations=self.EXTERNAL_TOOL_MAX_APPROVED_DESTINATIONS,
            max_provider_tool_declarations_per_request=(
                self.EXTERNAL_TOOL_MAX_PROVIDER_TOOL_DECLARATIONS_PER_REQUEST
            ),
            max_provider_tool_calls_per_request=(
                self.EXTERNAL_TOOL_MAX_PROVIDER_TOOL_CALLS_PER_REQUEST
            ),
        )

    def _validate_database_settings(self) -> None:
        if self.DATABASE_POOL_SIZE <= 0:
            raise ValueError("DATABASE_POOL_SIZE must be a positive integer")
        if self.DATABASE_MAX_OVERFLOW < 0:
            raise ValueError("DATABASE_MAX_OVERFLOW must be greater than or equal to 0")
        if self.DATABASE_POOL_TIMEOUT_SECONDS <= 0:
            raise ValueError("DATABASE_POOL_TIMEOUT_SECONDS must be a positive number")
        if self.DATABASE_POOL_RECYCLE_SECONDS <= 0:
            raise ValueError("DATABASE_POOL_RECYCLE_SECONDS must be a positive integer")
        if self.DATABASE_CONNECT_TIMEOUT_SECONDS <= 0:
            raise ValueError("DATABASE_CONNECT_TIMEOUT_SECONDS must be a positive number")
        if (
            self.DATABASE_STATEMENT_TIMEOUT_MS is not None
            and self.DATABASE_STATEMENT_TIMEOUT_MS <= 0
        ):
            raise ValueError("DATABASE_STATEMENT_TIMEOUT_MS must be a positive integer when set")

    def _validate_redis_rate_limit_settings(self) -> None:
        if self.ENABLE_REDIS_RATE_LIMITS and not self.REDIS_URL:
            raise ValueError("REDIS_URL is required when ENABLE_REDIS_RATE_LIMITS=true")

        if self.REDIS_CONNECT_TIMEOUT_SECONDS <= 0:
            raise ValueError("REDIS_CONNECT_TIMEOUT_SECONDS must be a positive number")
        if self.REDIS_SOCKET_TIMEOUT_SECONDS <= 0:
            raise ValueError("REDIS_SOCKET_TIMEOUT_SECONDS must be a positive number")

        for name in (
            "DEFAULT_RATE_LIMIT_REQUESTS_PER_MINUTE",
            "DEFAULT_RATE_LIMIT_TOKENS_PER_MINUTE",
            "DEFAULT_RATE_LIMIT_CONCURRENT_REQUESTS",
            "RATE_LIMIT_CONCURRENCY_TTL_SECONDS",
            "RATE_LIMIT_CONCURRENCY_HEARTBEAT_SECONDS",
            "RATE_LIMIT_CONCURRENCY_TTL_GRACE_SECONDS",
        ):
            value = getattr(self, name)
            if value is not None and value <= 0:
                raise ValueError(f"{name} must be a positive integer when set")

        if self.RATE_LIMIT_CONCURRENCY_HEARTBEAT_SECONDS >= self.RATE_LIMIT_CONCURRENCY_TTL_SECONDS:
            raise ValueError(
                "RATE_LIMIT_CONCURRENCY_HEARTBEAT_SECONDS must be less than "
                "RATE_LIMIT_CONCURRENCY_TTL_SECONDS"
            )

        for name in (
            "LAZY_THROTTLING_MAX_WAIT_SECONDS",
            "LAZY_THROTTLING_MAX_WAITING_PER_KEY",
            "LAZY_THROTTLING_MAX_WAITING_TOTAL",
            "LAZY_THROTTLING_WAITING_LEASE_TTL_SECONDS",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")

        # A waiting lease must not expire while its waiter is still eligible:
        # the lease lifetime must outlive the max-wait ceiling (plus margin).
        if (
            self.LAZY_THROTTLING_WAITING_LEASE_TTL_SECONDS
            <= self.LAZY_THROTTLING_MAX_WAIT_SECONDS + 30
        ):
            raise ValueError(
                "LAZY_THROTTLING_WAITING_LEASE_TTL_SECONDS must exceed "
                "LAZY_THROTTLING_MAX_WAIT_SECONDS by at least 30 seconds so a "
                "waiting lease cannot expire while its waiter is still "
                "eligible"
            )

    def _validate_email_settings(self) -> None:
        if self.SMTP_PORT <= 0:
            raise ValueError("SMTP_PORT must be a positive integer")
        if self.SMTP_TIMEOUT_SECONDS <= 0:
            raise ValueError("SMTP_TIMEOUT_SECONDS must be a positive number")
        if self.EMAIL_KEY_SECRET_MAX_AGE_SECONDS <= 0:
            raise ValueError("EMAIL_KEY_SECRET_MAX_AGE_SECONDS must be a positive integer")
        if self.ENABLE_EMAIL_DELIVERY:
            if not self.SMTP_HOST:
                raise ValueError("SMTP_HOST is required when ENABLE_EMAIL_DELIVERY=true")
            if not self.SMTP_FROM:
                raise ValueError("SMTP_FROM is required when ENABLE_EMAIL_DELIVERY=true")

    def _validate_reconciliation_settings(self) -> None:
        if self.RECONCILIATION_INTERVAL_SECONDS <= 0:
            raise ValueError("RECONCILIATION_INTERVAL_SECONDS must be a positive integer")
        if self.RECONCILIATION_EXPIRED_RESERVATION_LIMIT <= 0:
            raise ValueError("RECONCILIATION_EXPIRED_RESERVATION_LIMIT must be a positive integer")
        if self.RECONCILIATION_PROVIDER_COMPLETED_LIMIT <= 0:
            raise ValueError("RECONCILIATION_PROVIDER_COMPLETED_LIMIT must be a positive integer")
        if self.RECONCILIATION_EXTERNAL_TOOL_HOLD_LIMIT <= 0:
            raise ValueError("RECONCILIATION_EXTERNAL_TOOL_HOLD_LIMIT must be a positive integer")
        if self.RECONCILIATION_EXPIRED_RESERVATION_OLDER_THAN_SECONDS < 0:
            raise ValueError(
                "RECONCILIATION_EXPIRED_RESERVATION_OLDER_THAN_SECONDS must be greater than or equal to 0"
            )
        if self.RECONCILIATION_PROVIDER_COMPLETED_OLDER_THAN_SECONDS < 0:
            raise ValueError(
                "RECONCILIATION_PROVIDER_COMPLETED_OLDER_THAN_SECONDS must be greater than or equal to 0"
            )
        if self.RECONCILIATION_ALERT_WEBHOOK_TIMEOUT_SECONDS <= 0:
            raise ValueError(
                "RECONCILIATION_ALERT_WEBHOOK_TIMEOUT_SECONDS must be a positive number"
            )
        if self.RECONCILIATION_ALERT_MIN_EXPIRED_RESERVATIONS < 0:
            raise ValueError(
                "RECONCILIATION_ALERT_MIN_EXPIRED_RESERVATIONS must be greater than or equal to 0"
            )
        if self.RECONCILIATION_ALERT_MIN_PROVIDER_COMPLETED < 0:
            raise ValueError(
                "RECONCILIATION_ALERT_MIN_PROVIDER_COMPLETED must be greater than or equal to 0"
            )
        if self.RECONCILIATION_ALERT_MIN_EXTERNAL_TOOL_HOLDS < 0:
            raise ValueError(
                "RECONCILIATION_ALERT_MIN_EXTERNAL_TOOL_HOLDS must be greater than or equal to 0"
            )
        if self.ENABLE_RECONCILIATION_ALERTS:
            if not self.RECONCILIATION_ALERT_WEBHOOK_URL:
                raise ValueError(
                    "RECONCILIATION_ALERT_WEBHOOK_URL is required when ENABLE_RECONCILIATION_ALERTS=true"
                )
            parsed = urlparse(self.RECONCILIATION_ALERT_WEBHOOK_URL)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("RECONCILIATION_ALERT_WEBHOOK_URL must be an http or https URL")
        if self.PRICING_IMPORT_MAX_BYTES <= 0:
            raise ValueError("PRICING_IMPORT_MAX_BYTES must be a positive integer")
        if self.PRICING_IMPORT_MAX_ROWS <= 0:
            raise ValueError("PRICING_IMPORT_MAX_ROWS must be a positive integer")
        if self.ROUTE_IMPORT_MAX_BYTES <= 0:
            raise ValueError("ROUTE_IMPORT_MAX_BYTES must be a positive integer")
        if self.ROUTE_IMPORT_MAX_ROWS <= 0:
            raise ValueError("ROUTE_IMPORT_MAX_ROWS must be a positive integer")
        if self.FX_IMPORT_MAX_BYTES <= 0:
            raise ValueError("FX_IMPORT_MAX_BYTES must be a positive integer")
        if self.FX_IMPORT_MAX_ROWS <= 0:
            raise ValueError("FX_IMPORT_MAX_ROWS must be a positive integer")
        if self.KEY_IMPORT_MAX_BYTES <= 0:
            raise ValueError("KEY_IMPORT_MAX_BYTES must be a positive integer")
        if self.KEY_IMPORT_MAX_ROWS <= 0:
            raise ValueError("KEY_IMPORT_MAX_ROWS must be a positive integer")
        if self.ADMIN_USAGE_EXPORT_MAX_ROWS <= 0:
            raise ValueError("ADMIN_USAGE_EXPORT_MAX_ROWS must be a positive integer")
        if self.ADMIN_AUDIT_EXPORT_MAX_ROWS <= 0:
            raise ValueError("ADMIN_AUDIT_EXPORT_MAX_ROWS must be a positive integer")

    def _validate_admin_session_settings(self) -> None:
        if self.ADMIN_SESSION_TTL_SECONDS <= 0:
            raise ValueError("ADMIN_SESSION_TTL_SECONDS must be a positive integer")
        if self.ADMIN_CSRF_TTL_SECONDS <= 0:
            raise ValueError("ADMIN_CSRF_TTL_SECONDS must be a positive integer")
        if self.ADMIN_LOGIN_MAX_FAILED_ATTEMPTS <= 0:
            raise ValueError("ADMIN_LOGIN_MAX_FAILED_ATTEMPTS must be a positive integer")
        if self.ADMIN_LOGIN_WINDOW_SECONDS <= 0:
            raise ValueError("ADMIN_LOGIN_WINDOW_SECONDS must be a positive integer")
        if self.ADMIN_LOGIN_LOCKOUT_SECONDS <= 0:
            raise ValueError("ADMIN_LOGIN_LOCKOUT_SECONDS must be a positive integer")

        if not self.ADMIN_SESSION_COOKIE_NAME.strip():
            raise ValueError("ADMIN_SESSION_COOKIE_NAME cannot be empty")
        if not self.ADMIN_LOGIN_CSRF_COOKIE_NAME.strip():
            raise ValueError("ADMIN_LOGIN_CSRF_COOKIE_NAME cannot be empty")
        self.ADMIN_SESSION_COOKIE_NAME = self.ADMIN_SESSION_COOKIE_NAME.strip()
        self.ADMIN_LOGIN_CSRF_COOKIE_NAME = self.ADMIN_LOGIN_CSRF_COOKIE_NAME.strip()

        same_site = self.ADMIN_SESSION_COOKIE_SAMESITE.strip().lower()
        if same_site not in {"lax", "strict", "none"}:
            raise ValueError("ADMIN_SESSION_COOKIE_SAMESITE must be one of: lax, strict, none")
        self.ADMIN_SESSION_COOKIE_SAMESITE = same_site

        if (
            self.APP_ENV.lower() == "production"
            and same_site == "none"
            and self.ADMIN_SESSION_COOKIE_SECURE is False
        ):
            raise ValueError(
                "ADMIN_SESSION_COOKIE_SECURE must be true in production when SameSite=None"
            )

    def _validate_request_caps(self) -> None:
        from slaif_gateway.services.chat_completion_extensions import (
            parse_chat_completion_extensions,
        )

        parse_chat_completion_extensions(self.CHAT_COMPLETION_EXTENSIONS_JSON)
        for name in (
            "DEFAULT_MAX_OUTPUT_TOKENS",
            "HARD_MAX_OUTPUT_TOKENS",
            "HARD_MAX_INPUT_TOKENS",
            "CODEX_ABSOLUTE_MAX_INPUT_TOKENS",
            "CODEX_ABSOLUTE_MAX_OUTPUT_TOKENS",
            "CHAT_MAX_CHOICES_PER_REQUEST",
            "CHAT_MAX_MESSAGES_PER_REQUEST",
            "CHAT_MAX_MESSAGE_CONTENT_BYTES",
            "CHAT_MAX_TEXT_PARTS_PER_MESSAGE",
            "CHAT_MAX_IMAGES_PER_REQUEST",
            "CHAT_MAX_IMAGES_PER_MESSAGE",
            "CHAT_MAX_IMAGE_URL_BYTES",
            "CHAT_MAX_IMAGE_DATA_URL_BYTES",
            "CHAT_MAX_FILES_PER_REQUEST",
            "CHAT_MAX_FILES_PER_MESSAGE",
            "CHAT_MAX_FILE_DATA_BYTES",
            "CHAT_MAX_FILE_NAME_BYTES",
            "CHAT_MAX_AUDIO_INPUTS_PER_REQUEST",
            "CHAT_MAX_AUDIO_INPUTS_PER_MESSAGE",
            "CHAT_MAX_AUDIO_INPUT_DATA_BYTES",
            "AUDIO_SPEECH_MAX_INPUT_CHARS",
            "AUDIO_SPEECH_MAX_INSTRUCTIONS_BYTES",
            "AUDIO_UPLOAD_MAX_FILE_BYTES",
            "AUDIO_UPLOAD_MAX_FILENAME_BYTES",
            "AUDIO_TRANSCRIPTION_MAX_PROMPT_BYTES",
            "AUDIO_TRANSLATION_MAX_PROMPT_BYTES",
            "EMBEDDINGS_MAX_INPUT_ITEMS",
            "EMBEDDINGS_MAX_TEXT_ITEM_BYTES",
            "EMBEDDINGS_MAX_TOTAL_INPUT_BYTES",
            "EMBEDDINGS_MAX_TOKEN_ARRAY_LENGTH",
            "EMBEDDINGS_MAX_TOTAL_ESTIMATED_TOKENS",
            "EMBEDDINGS_MAX_DIMENSIONS",
            "EMBEDDINGS_MAX_USER_BYTES",
            "REALTIME_PCM_AUDIO_RATE",
            "REALTIME_CLIENT_SECRET_MIN_TTL_SECONDS",
            "REALTIME_CLIENT_SECRET_DEFAULT_TTL_SECONDS",
            "REALTIME_CLIENT_SECRET_MAX_TTL_SECONDS",
            "REALTIME_MAX_INSTRUCTIONS_BYTES",
            "REALTIME_DEFAULT_MAX_OUTPUT_TOKENS",
            "REALTIME_MAX_OUTPUT_TOKENS",
            "CHAT_MAX_TOOLS_PER_REQUEST",
            "CHAT_MAX_CUSTOM_TOOLS_PER_REQUEST",
            "CHAT_MAX_FUNCTIONS_PER_REQUEST",
            "CHAT_MAX_SINGLE_TOOL_SCHEMA_BYTES",
            "CHAT_MAX_TOTAL_TOOL_SCHEMA_BYTES",
            "CHAT_MAX_CUSTOM_TOOL_FORMAT_BYTES",
            "CHAT_MAX_CUSTOM_TOOL_GRAMMAR_BYTES",
            "CHAT_MAX_RESPONSE_FORMAT_SCHEMA_BYTES",
            "CHAT_MAX_METADATA_BYTES",
            "CHAT_MAX_METADATA_KEYS",
            "CHAT_MAX_STOP_SEQUENCES",
            "CHAT_MAX_STOP_SEQUENCE_BYTES",
            "CHAT_MAX_USER_FIELD_BYTES",
            "CHAT_MAX_PREDICTION_BYTES",
            "CHAT_MAX_STREAM_OPTIONS_BYTES",
            "CHAT_MAX_LOGIT_BIAS_BYTES",
            "CHAT_MAX_TOOL_NAME_BYTES",
            "CHAT_MAX_TOOL_DESCRIPTION_BYTES",
            "CHAT_MAX_CUSTOM_TOOL_NAME_BYTES",
            "CHAT_MAX_CUSTOM_TOOL_DESCRIPTION_BYTES",
            "CHAT_MAX_METADATA_KEY_BYTES",
            "CHAT_STREAMING_LIVE_BURN_MAX_ABS_TOKEN_MARGIN",
            "RESPONSES_STREAMING_LIVE_BURN_MAX_ABS_TOKEN_MARGIN",
            "RESPONSES_MAX_INPUT_TEXT_BYTES",
            "RESPONSES_MAX_INPUT_ITEMS",
            "RESPONSES_MAX_INPUT_ITEM_TEXT_BYTES",
            "RESPONSES_MAX_TOTAL_INPUT_TEXT_BYTES",
            "RESPONSES_MAX_TEXT_CONTENT_PARTS_PER_ITEM",
            "RESPONSES_MAX_INSTRUCTIONS_BYTES",
            "RESPONSES_MAX_METADATA_BYTES",
            "RESPONSES_MAX_METADATA_KEYS",
            "RESPONSES_MAX_STREAM_OPTIONS_BYTES",
            "RESPONSES_MAX_TEXT_FORMAT_BYTES",
            "RESPONSES_MAX_JSON_SCHEMA_BYTES",
            "RESPONSES_MAX_TEXT_FORMAT_NAME_BYTES",
            "RESPONSES_MAX_TEXT_FORMAT_DESCRIPTION_BYTES",
            "RESPONSES_MAX_TOOLS_PER_REQUEST",
            "RESPONSES_MAX_FUNCTION_TOOLS_PER_REQUEST",
            "RESPONSES_MAX_CUSTOM_TOOLS_PER_REQUEST",
            "RESPONSES_MAX_FUNCTION_TOOL_NAME_BYTES",
            "RESPONSES_MAX_FUNCTION_TOOL_DESCRIPTION_BYTES",
            "RESPONSES_MAX_SINGLE_FUNCTION_TOOL_SCHEMA_BYTES",
            "RESPONSES_MAX_TOTAL_FUNCTION_TOOL_SCHEMA_BYTES",
            "RESPONSES_MAX_FUNCTION_CALL_OUTPUT_BYTES",
            "RESPONSES_MAX_CUSTOM_TOOL_NAME_BYTES",
            "RESPONSES_MAX_CUSTOM_TOOL_DESCRIPTION_BYTES",
            "RESPONSES_MAX_CUSTOM_TOOL_FORMAT_DEFINITION_BYTES",
            "RESPONSES_MAX_TOTAL_CUSTOM_TOOL_FORMAT_BYTES",
            "RESPONSES_MAX_CUSTOM_TOOL_CALL_OUTPUT_BYTES",
            "RESPONSES_MAX_IMAGE_URL_BYTES",
            "RESPONSES_MAX_IMAGE_DATA_URL_BYTES",
            "RESPONSES_MAX_TOTAL_IMAGE_DATA_URL_BYTES",
            "RESPONSES_MAX_FILE_PARTS_PER_REQUEST",
            "RESPONSES_MAX_FILE_URL_BYTES",
            "RESPONSES_MAX_FILE_DATA_URL_BYTES",
            "RESPONSES_MAX_TOTAL_FILE_DATA_URL_BYTES",
            "RESPONSES_MAX_FILE_NAME_BYTES",
            "RESPONSES_MAX_PREVIOUS_RESPONSE_ID_BYTES",
            "RESPONSES_MAX_CONVERSATION_ID_BYTES",
            "RESPONSES_COMPACT_DEFAULT_MAX_OUTPUT_TOKENS",
            "RESPONSES_COMPACT_HARD_MAX_OUTPUT_TOKENS",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if self.RESPONSES_MAX_IMAGE_PARTS_PER_REQUEST < 0:
            raise ValueError("RESPONSES_MAX_IMAGE_PARTS_PER_REQUEST must be non-negative")
        if self.DEFAULT_MAX_OUTPUT_TOKENS > self.HARD_MAX_OUTPUT_TOKENS:
            raise ValueError("DEFAULT_MAX_OUTPUT_TOKENS must be <= HARD_MAX_OUTPUT_TOKENS")
        if (
            self.RESPONSES_COMPACT_DEFAULT_MAX_OUTPUT_TOKENS
            > self.RESPONSES_COMPACT_HARD_MAX_OUTPUT_TOKENS
        ):
            raise ValueError(
                "RESPONSES_COMPACT_DEFAULT_MAX_OUTPUT_TOKENS must be <= "
                "RESPONSES_COMPACT_HARD_MAX_OUTPUT_TOKENS"
            )
        if self.CHAT_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER <= 0:
            raise ValueError("CHAT_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER must be positive")
        if self.CHAT_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR < 0:
            raise ValueError(
                "CHAT_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR must be non-negative"
            )
        _validate_audio_option_set(
            self.CHAT_ALLOWED_AUDIO_INPUT_FORMATS,
            allowed_values=_SUPPORTED_CHAT_AUDIO_INPUT_FORMATS,
            field_name="CHAT_ALLOWED_AUDIO_INPUT_FORMATS",
        )
        _validate_audio_option_set(
            self.CHAT_ALLOWED_AUDIO_OUTPUT_FORMATS,
            allowed_values=_SUPPORTED_CHAT_AUDIO_OUTPUT_FORMATS,
            field_name="CHAT_ALLOWED_AUDIO_OUTPUT_FORMATS",
        )
        _validate_audio_option_set(
            self.CHAT_ALLOWED_AUDIO_OUTPUT_VOICES,
            allowed_values=_SUPPORTED_CHAT_AUDIO_OUTPUT_VOICES,
            field_name="CHAT_ALLOWED_AUDIO_OUTPUT_VOICES",
        )
        _validate_audio_option_set(
            self.AUDIO_SPEECH_ALLOWED_RESPONSE_FORMATS,
            allowed_values=_SUPPORTED_AUDIO_SPEECH_RESPONSE_FORMATS,
            field_name="AUDIO_SPEECH_ALLOWED_RESPONSE_FORMATS",
        )
        _validate_audio_option_set(
            self.AUDIO_SPEECH_ALLOWED_VOICES,
            allowed_values=_SUPPORTED_AUDIO_SPEECH_VOICES,
            field_name="AUDIO_SPEECH_ALLOWED_VOICES",
        )
        _validate_audio_option_set(
            self.AUDIO_UPLOAD_ALLOWED_EXTENSIONS,
            allowed_values=_SUPPORTED_AUDIO_UPLOAD_EXTENSIONS,
            field_name="AUDIO_UPLOAD_ALLOWED_EXTENSIONS",
        )
        _validate_audio_option_set(
            self.AUDIO_UPLOAD_ALLOWED_MIME_TYPES,
            allowed_values=_SUPPORTED_AUDIO_UPLOAD_MIME_TYPES,
            field_name="AUDIO_UPLOAD_ALLOWED_MIME_TYPES",
        )
        _validate_audio_option_set(
            self.AUDIO_TRANSCRIPTION_ALLOWED_RESPONSE_FORMATS,
            allowed_values=_SUPPORTED_AUDIO_TRANSCRIPTION_RESPONSE_FORMATS,
            field_name="AUDIO_TRANSCRIPTION_ALLOWED_RESPONSE_FORMATS",
        )
        _validate_audio_option_set(
            self.AUDIO_TRANSLATION_ALLOWED_RESPONSE_FORMATS,
            allowed_values=_SUPPORTED_AUDIO_TRANSLATION_RESPONSE_FORMATS,
            field_name="AUDIO_TRANSLATION_ALLOWED_RESPONSE_FORMATS",
        )
        _validate_audio_option_set(
            self.AUDIO_TRANSCRIPTION_ALLOWED_INCLUDE_VALUES,
            allowed_values=_SUPPORTED_AUDIO_TRANSCRIPTION_INCLUDE_VALUES,
            field_name="AUDIO_TRANSCRIPTION_ALLOWED_INCLUDE_VALUES",
        )
        _validate_audio_option_set(
            self.AUDIO_ALLOWED_TIMESTAMP_GRANULARITIES,
            allowed_values=_SUPPORTED_AUDIO_TIMESTAMP_GRANULARITIES,
            field_name="AUDIO_ALLOWED_TIMESTAMP_GRANULARITIES",
        )
        _validate_nonempty_csv(
            self.AUDIO_SPEECH_ALLOWED_MODELS, field_name="AUDIO_SPEECH_ALLOWED_MODELS"
        )
        _validate_nonempty_csv(
            self.AUDIO_TRANSCRIPTION_ALLOWED_MODELS,
            field_name="AUDIO_TRANSCRIPTION_ALLOWED_MODELS",
        )
        _validate_nonempty_csv(
            self.AUDIO_TRANSLATION_ALLOWED_MODELS,
            field_name="AUDIO_TRANSLATION_ALLOWED_MODELS",
        )
        _validate_audio_option_set(
            self.REALTIME_ALLOWED_AUDIO_FORMAT_TYPES,
            allowed_values=_SUPPORTED_REALTIME_AUDIO_FORMAT_TYPES,
            field_name="REALTIME_ALLOWED_AUDIO_FORMAT_TYPES",
        )
        _validate_audio_option_set(
            self.REALTIME_ALLOWED_VOICES,
            allowed_values=_SUPPORTED_REALTIME_AUDIO_VOICES,
            field_name="REALTIME_ALLOWED_VOICES",
        )
        if (
            self.REALTIME_CLIENT_SECRET_DEFAULT_TTL_SECONDS
            < self.REALTIME_CLIENT_SECRET_MIN_TTL_SECONDS
        ):
            raise ValueError(
                "REALTIME_CLIENT_SECRET_DEFAULT_TTL_SECONDS must be >= REALTIME_CLIENT_SECRET_MIN_TTL_SECONDS"
            )
        if (
            self.REALTIME_CLIENT_SECRET_MAX_TTL_SECONDS
            < self.REALTIME_CLIENT_SECRET_DEFAULT_TTL_SECONDS
        ):
            raise ValueError(
                "REALTIME_CLIENT_SECRET_MAX_TTL_SECONDS must be >= REALTIME_CLIENT_SECRET_DEFAULT_TTL_SECONDS"
            )
        if self.REALTIME_MAX_OUTPUT_TOKENS > 4096:
            raise ValueError("REALTIME_MAX_OUTPUT_TOKENS must be <= 4096 for the current GA subset")
        if self.REALTIME_DEFAULT_MAX_OUTPUT_TOKENS > self.REALTIME_MAX_OUTPUT_TOKENS:
            raise ValueError(
                "REALTIME_DEFAULT_MAX_OUTPUT_TOKENS must be <= REALTIME_MAX_OUTPUT_TOKENS"
            )
        if self.CHAT_ALLOW_AUDIO_INPUT_DATA_URLS:
            raise ValueError(
                "CHAT_ALLOW_AUDIO_INPUT_DATA_URLS is not supported until explicit Chat audio "
                "data-URL validation, accounting, and tests are implemented"
            )
        if self.CHAT_ALLOW_CUSTOM_AUDIO_OUTPUT_VOICES:
            raise ValueError(
                "CHAT_ALLOW_CUSTOM_AUDIO_OUTPUT_VOICES is not supported until custom audio-output "
                "voice policy and accounting are implemented"
            )
        if self.CHAT_ALLOW_STREAMING_AUDIO_OUTPUT:
            raise ValueError(
                "CHAT_ALLOW_STREAMING_AUDIO_OUTPUT is not supported until streaming audio "
                "live-burn accounting is implemented"
            )
        if self.CHAT_ALLOW_AUDIO_OUTPUT_WITH_N_CHOICES:
            raise ValueError(
                "CHAT_ALLOW_AUDIO_OUTPUT_WITH_N_CHOICES is not supported until non-streaming "
                "audio-output multi-choice accounting and response-shape handling are implemented"
            )
        if self.RESPONSES_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER <= 0:
            raise ValueError("RESPONSES_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER must be positive")
        if self.RESPONSES_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR < 0:
            raise ValueError(
                "RESPONSES_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR must be non-negative"
            )

    def _validate_calibration_settings(self) -> None:
        if self.TRUSTED_CALIBRATION_MAX_REQUESTS <= 0:
            raise ValueError("TRUSTED_CALIBRATION_MAX_REQUESTS must be a positive integer")
        if self.TRUSTED_CALIBRATION_MAX_VALID_DAYS <= 0:
            raise ValueError("TRUSTED_CALIBRATION_MAX_VALID_DAYS must be a positive integer")

    def _validate_request_id_header(self) -> None:
        header = self.REQUEST_ID_HEADER.strip()
        if not header:
            raise ValueError("REQUEST_ID_HEADER cannot be empty")
        if any(ch.isspace() for ch in header):
            raise ValueError("REQUEST_ID_HEADER cannot contain whitespace")
        if any(ord(ch) < 33 or ord(ch) == 127 for ch in header):
            raise ValueError("REQUEST_ID_HEADER cannot contain control characters")
        self.REQUEST_ID_HEADER = header

    def _validate_request_diagnostics_settings(self) -> None:
        if not 1 <= self.REQUEST_DIAGNOSTICS_RETENTION_SECONDS <= 2_592_000:
            raise ValueError(
                "REQUEST_DIAGNOSTICS_RETENTION_SECONDS must be between 1 and 2592000"
            )
        if not 1 <= self.REQUEST_DIAGNOSTICS_MAX_RECORDS <= 100_000:
            raise ValueError(
                "REQUEST_DIAGNOSTICS_MAX_RECORDS must be between 1 and 100000"
            )
        if not 10 <= self.REQUEST_DIAGNOSTICS_WRITE_TIMEOUT_MS <= 1000:
            raise ValueError(
                "REQUEST_DIAGNOSTICS_WRITE_TIMEOUT_MS must be between 10 and 1000"
            )

    @staticmethod
    def _validate_production_secret(name: str, value: str | None) -> None:
        if not value:
            raise ValueError(f"{name} is required when APP_ENV=production")

        if is_placeholder_secret(value):
            raise ValueError(f"{name} cannot contain placeholder text in production")

        if len(value) < _MIN_PRODUCTION_SECRET_LENGTH:
            raise ValueError(
                f"{name} must be at least {_MIN_PRODUCTION_SECRET_LENGTH} characters in production"
            )

    def _validate_production_provider_secrets(self) -> None:
        if self.ENABLE_OPENAI_PROVIDER:
            validate_provider_secret_present(
                "OPENAI_UPSTREAM_API_KEY",
                self.OPENAI_UPSTREAM_API_KEY,
            )
        if self.ENABLE_OPENROUTER_PROVIDER:
            validate_provider_secret_present(
                "OPENROUTER_API_KEY",
                self.OPENROUTER_API_KEY,
            )

    def _validate_openai_api_key_boundary(self) -> None:
        client_key = os.getenv(CLIENT_GATEWAY_KEY_ENV_VAR)
        if not client_key:
            return
        if looks_like_real_upstream_openai_key(
            client_key,
            gateway_prefixes=self.get_gateway_key_accepted_prefixes(),
        ):
            raise ValueError(
                f"{CLIENT_GATEWAY_KEY_ENV_VAR} is reserved for clients; use OPENAI_UPSTREAM_API_KEY for "
                "the gateway's upstream OpenAI provider key"
            )

    @staticmethod
    def _validate_required_encryption_key(name: str, value: str | None) -> None:
        if not value:
            raise ValueError(f"{name} is required when APP_ENV=production")

    @staticmethod
    def _validate_encryption_key_shape(value: str) -> None:
        padding = "=" * (-len(value) % 4)
        try:
            key_bytes = base64.urlsafe_b64decode(value + padding)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(
                "ONE_TIME_SECRET_ENCRYPTION_KEY must be base64url-encoded 32-byte key material"
            ) from exc

        if len(key_bytes) != _ONE_TIME_SECRET_KEY_BYTES:
            raise ValueError("ONE_TIME_SECRET_ENCRYPTION_KEY must decode to exactly 32 bytes")

    @staticmethod
    def _validate_gateway_key_prefix(prefix: str) -> None:
        if not prefix:
            raise ValueError("Gateway key prefix cannot be empty")
        if any(ch.isspace() for ch in prefix):
            raise ValueError("Gateway key prefix cannot contain whitespace")
        if "." in prefix:
            raise ValueError("Gateway key prefix cannot contain '.'")
        if "/" in prefix or "\\" in prefix:
            raise ValueError("Gateway key prefix cannot contain slash characters")
        if '"' in prefix or "'" in prefix:
            raise ValueError("Gateway key prefix cannot contain quotes")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in prefix):
            raise ValueError("Gateway key prefix cannot contain control characters")
        if not _GATEWAY_PREFIX_PATTERN.fullmatch(prefix):
            raise ValueError(
                "Gateway key prefix must start with 'sk-', end with '-', and use lowercase "
                "ASCII letters, digits, and hyphens only"
            )

    def get_gateway_key_prefix(self) -> str:
        """Return active gateway key prefix after validation."""
        prefix = self.GATEWAY_KEY_PREFIX.strip()
        self._validate_gateway_key_prefix(prefix)
        return prefix

    def get_gateway_key_accepted_prefixes(self) -> tuple[str, ...]:
        """Return normalized accepted gateway key prefixes."""
        raw = self.GATEWAY_KEY_ACCEPTED_PREFIXES
        if raw is None:
            prefixes = (self.get_gateway_key_prefix(),)
        else:
            prefixes = tuple(item.strip() for item in raw.split(",") if item.strip())
            if not prefixes:
                raise ValueError("GATEWAY_KEY_ACCEPTED_PREFIXES cannot be empty")

        for prefix in prefixes:
            self._validate_gateway_key_prefix(prefix)

        if self.get_gateway_key_prefix() not in prefixes:
            raise ValueError("GATEWAY_KEY_ACCEPTED_PREFIXES must include GATEWAY_KEY_PREFIX")

        return prefixes

    def get_hmac_secret(self, version: str) -> str | None:
        """Return configured HMAC secret for the requested version."""
        normalized = version.strip()
        if not normalized:
            return None

        versioned_name = f"TOKEN_HMAC_SECRET_V{normalized}"
        versioned_secret = os.getenv(versioned_name) or getattr(self, versioned_name, None)
        if versioned_secret:
            return versioned_secret

        if self.APP_ENV.lower() != "production" and normalized == "1" and self.TOKEN_HMAC_SECRET:
            return self.TOKEN_HMAC_SECRET

        return None

    def get_active_hmac_secret(self) -> tuple[str, str]:
        """Return active HMAC version and secret."""
        version = self.ACTIVE_HMAC_KEY_VERSION.strip()
        if not version:
            raise ValueError("ACTIVE_HMAC_KEY_VERSION cannot be empty")

        secret = self.get_hmac_secret(version)
        if not secret:
            raise ValueError(f"TOKEN_HMAC_SECRET_V{version} is required for active HMAC version")
        return version, secret

    def metrics_require_auth(self) -> bool:
        """Return whether /metrics should require explicit exposure controls."""
        if self.METRICS_REQUIRE_AUTH is not None:
            return self.METRICS_REQUIRE_AUTH
        if self.APP_ENV.lower() == "production":
            return not self.METRICS_PUBLIC_IN_PRODUCTION
        return False

    def readyz_include_details(self) -> bool:
        """Return whether /readyz should expose detailed revision information."""
        if self.READYZ_INCLUDE_DETAILS is not None:
            return self.READYZ_INCLUDE_DETAILS
        return self.APP_ENV.lower() != "production"

    def get_metrics_allowed_ips(self) -> tuple[str, ...]:
        """Return normalized IP allowlist entries for /metrics."""
        if not self.METRICS_ALLOWED_IPS:
            return ()
        return tuple(item.strip() for item in self.METRICS_ALLOWED_IPS.split(",") if item.strip())

    def rate_limit_fail_closed(self) -> bool:
        """Return Redis rate-limit failure policy for the current environment."""
        if self.RATE_LIMIT_FAIL_CLOSED is not None:
            return self.RATE_LIMIT_FAIL_CLOSED
        return self.APP_ENV.lower() == "production"

    def admin_session_cookie_secure(self) -> bool:
        """Return whether admin session cookies should use Secure."""
        if self.ADMIN_SESSION_COOKIE_SECURE is not None:
            return self.ADMIN_SESSION_COOKIE_SECURE
        return self.APP_ENV.lower() == "production"

    def get_celery_broker_url(self) -> str | None:
        """Return Celery broker URL, defaulting to Redis when configured."""
        return self.CELERY_BROKER_URL or self.REDIS_URL


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()


def is_placeholder_secret(value: str | None) -> bool:
    """Return whether a configured secret is an obvious placeholder."""
    if value is None:
        return False
    normalized = value.strip().lower()
    if not normalized:
        return True
    if normalized in {"test", "sk-test"}:
        return True
    if normalized.startswith("sk-test"):
        return True
    return any(placeholder in normalized for placeholder in _PLACEHOLDER_SECRET_SUBSTRINGS)


def validate_provider_secret_present(name: str, value: str | None) -> None:
    """Validate that an enabled production provider has plausible secret material."""
    if value is None or not value.strip():
        raise ValueError(f"{name} is required in production when the provider is enabled")
    if is_placeholder_secret(value):
        raise ValueError(f"{name} cannot contain placeholder text in production")
    if any(ch.isspace() for ch in value.strip()):
        raise ValueError(f"{name} cannot contain whitespace")
    if len(value.strip()) < _MIN_PROVIDER_SECRET_LENGTH:
        raise ValueError(
            f"{name} must be at least {_MIN_PROVIDER_SECRET_LENGTH} characters in production"
        )


def _validate_audio_option_set(
    raw_value: str,
    *,
    allowed_values: frozenset[str],
    field_name: str,
) -> None:
    parsed = {item.strip().lower() for item in raw_value.split(",") if item.strip()}
    if not parsed:
        raise ValueError(f"{field_name} must contain at least one supported value")
    unsupported = sorted(parsed - allowed_values)
    if unsupported:
        joined = ", ".join(unsupported)
        raise ValueError(f"{field_name} contains unsupported values: {joined}")


def _validate_nonempty_csv(raw_value: str, *, field_name: str) -> None:
    parsed = [item.strip() for item in raw_value.split(",") if item.strip()]
    if not parsed:
        raise ValueError(f"{field_name} must contain at least one supported value")


def looks_like_real_upstream_openai_key(
    value: str | None,
    *,
    gateway_prefixes: tuple[str, ...] = ("sk-slaif-",),
) -> bool:
    """Conservatively detect likely server-side provider keys in OPENAI_API_KEY."""
    if value is None:
        return False
    normalized = value.strip()
    if not normalized.startswith("sk-"):
        return False
    if is_placeholder_secret(normalized):
        return False
    if len(normalized) < _MIN_PROVIDER_SECRET_LENGTH:
        return False
    return not any(normalized.startswith(prefix) for prefix in gateway_prefixes)
