"""PostgreSQL qualification for the Codex positional tool-history lifecycle.

Objective 226-b secondary scope.  Exercises the public gateway entry
(``handle_response_create``) and the audited key-profile migration against
the real PostgreSQL fixture on the committed fixed runtime.  All
key/route/provider rows are synthetic test rows inside the rollback-only
session transaction; the exact rev-16 profile module is served from the
client-module registry by a test-scoped fixture with complete restoration.
"""

from __future__ import annotations

import copy
import json
import uuid
from types import SimpleNamespace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, inspect as sa_inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from slaif_gateway.api.errors import OpenAICompatibleError
from slaif_gateway.api.policy_errors import openai_error_from_request_policy_error
from slaif_gateway.config import Settings
from slaif_gateway.db.models import (
    AuditLog,
    CodexReplayReference,
    GatewayKey,
    QuotaReservation,
    UsageLedger,
)
from slaif_gateway.db.repositories.audit import AuditRepository
from slaif_gateway.db.repositories.codex_replay import CodexReplayReferencesRepository
from slaif_gateway.db.repositories.cohorts import CohortsRepository
from slaif_gateway.db.repositories.keys import GatewayKeysRepository
from slaif_gateway.db.repositories.owners import OwnersRepository
from slaif_gateway.db.repositories.pricing import PricingRulesRepository
from slaif_gateway.db.repositories.routing import ModelRoutesRepository
from slaif_gateway.db.repositories.usage import UsageLedgerRepository
from slaif_gateway.modules.clients.codex_0162 import (
    CODEX_0162_CLIENT_MODULE_ID,
    build_codex_0162_client_module,
)
from slaif_gateway.modules.codex_profile_data import load_codex_profile_file
from slaif_gateway.modules.servers.local_coding_vllm.adapter import LocalCodingVLLMAdapter
from slaif_gateway.modules.servers.local_coding_vllm.codec import vllm_wire_name
from slaif_gateway.modules.servers.local_coding.adapter import LocalCodingAdapter
from slaif_gateway.modules.servers.upstream_llm.adapter import ConfiguredUpstreamLLMAdapter
from slaif_gateway.schemas.auth import AuthenticatedGatewayKey
from slaif_gateway.schemas.openai import ResponsesCreateRequest
from slaif_gateway.services import responses_gateway
from slaif_gateway.services.responses_gateway import handle_response_create
from slaif_gateway.services.codex_module_upgrade import (
    CodexModuleUpgradeError,
    migrate_codex_0162_key_profile,
)
from slaif_gateway.services.policy_errors import RequestPolicyError
from slaif_gateway.services.codex_replay_service import CodexReplayService
from slaif_gateway.services.responses_request_policy import (
    TEXT_FORMAT_JSON_OBJECT,
    TEXT_FORMAT_JSON_SCHEMA,
    CodexReplayRequestCandidate,
)
from slaif_gateway.services.responses_route_capabilities import (
    enforce_responses_route_capabilities,
)
from tests.unit.test_codex_tool_history_replay_wiring import (
    base_model,
    call,
    decl,
    fn,
    ns,
    notice,
    out,
    user,
)
from tests.unit.test_local_coding_vllm import CAPS as VLLM_CAPS
from tests.unit.test_upstream_llm_adapter import (
    capabilities as upstream_route_capabilities,
)
from tests.unit.test_responses_text_lifecycle import text_events
from tests.unit.test_responses_text_sparse_lifecycle import direct_repair_events, sparse_events

_PROFILE_DIR = Path(__file__).resolve().parents[2] / "app/slaif_gateway/modules/clients/profiles"
# The two consecutive shipped profiles under qualification: revision 15 is
# the previous production pin, revision 16 adds the positional tool-history
# dialect feature.  Digests are the canonical profile-data digests.
_PROFILE_REV15 = load_codex_profile_file(_PROFILE_DIR / "codex-0.167.0.json")
_PROFILE_REV16 = load_codex_profile_file(_PROFILE_DIR / "codex-0.167.1.json")

_REV15_VERSION = "15"
_REV15_DIGEST = "9634f95de985d8c06fd0b09af3358ae589a14b828d4d4c357d4f98bcafec6a5d"
_REV16_VERSION = "16"
_REV16_DIGEST = "cff9f7b56966eb2068fdbeb203fe04ac32890e34524200372c2d3f2a30e566ed"

assert _PROFILE_REV15.module_id == CODEX_0162_CLIENT_MODULE_ID
assert _PROFILE_REV15.revision == _REV15_VERSION
assert _PROFILE_REV15.digest == _REV15_DIGEST
assert _PROFILE_REV16.module_id == CODEX_0162_CLIENT_MODULE_ID
assert _PROFILE_REV16.revision == _REV16_VERSION
assert _PROFILE_REV16.digest == _REV16_DIGEST


@pytest.fixture
def rev16_client_module(monkeypatch: pytest.MonkeyPatch):
    """Serve the exact rev-16 profile module from the registry for one test.

    Swaps the registry backing entry (visible through the immutable proxy
    used by ``get_client_module``) and restores the prior entry, instance
    global, and bootstrap flag on teardown.  No process bootstrap is
    mutated or consumed.
    """
    from slaif_gateway.modules.clients import registry as client_registry

    module = build_codex_0162_client_module(_PROFILE_REV16)
    assert module.module_version == _REV16_VERSION
    assert module.fixture_sha256 == _REV16_DIGEST
    old_entry = client_registry._CLIENT_MODULE_REGISTRY_ENTRIES[
        CODEX_0162_CLIENT_MODULE_ID
    ]
    old_instance = client_registry.CODEX_0162_CLIENT_MODULE_INSTANCE
    old_bound = client_registry._CODEX_0162_BOOTSTRAP_BOUND
    client_registry._CLIENT_MODULE_REGISTRY_ENTRIES[
        CODEX_0162_CLIENT_MODULE_ID
    ] = module
    client_registry.CODEX_0162_CLIENT_MODULE_INSTANCE = module
    try:
        yield module
    finally:
        client_registry._CLIENT_MODULE_REGISTRY_ENTRIES[
            CODEX_0162_CLIENT_MODULE_ID
        ] = old_entry
        client_registry.CODEX_0162_CLIENT_MODULE_INSTANCE = old_instance
        client_registry._CODEX_0162_BOOTSTRAP_BOUND = old_bound


_HMAC_SECRET = "oap226-qualification-replay-hmac-secret"
_TTL_SECONDS = 86400


def _replay_settings() -> Settings:
    return Settings(
        APP_ENV="development",
        TOKEN_HMAC_SECRET=_HMAC_SECRET,
        ACTIVE_HMAC_KEY_VERSION="1",
        CODEX_REPLAY_REFERENCE_TTL_SECONDS=_TTL_SECONDS,
    )


def _pin(version: str, digest: str) -> dict[str, object]:
    return {
        "id": CODEX_0162_CLIENT_MODULE_ID,
        "version": version,
        "fixture_sha256": digest,
    }


def _responses_policy(
    pin: dict[str, object],
    allowed_capabilities: tuple[str, ...] = (
        "codex_request_envelope",
        "codex_client_tools",
        "codex_streaming_tool_events",
    ),
) -> dict[str, object]:
    return {
        "version": 1,
        "allowed_capabilities": list(allowed_capabilities),
        "client_module": pin,
    }


async def _seed_key(
    session: AsyncSession,
    *,
    pin: dict[str, object],
    allowed_providers: tuple[str, ...],
    allowed_capabilities: tuple[str, ...] = (
        "codex_request_envelope",
        "codex_client_tools",
        "codex_streaming_tool_events",
    ),
) -> tuple[object, object, object]:
    """Create owner/cohort/key with non-default restrictions, limits, and usage."""
    unique = uuid.uuid4().hex
    now = datetime.now(UTC)
    owners = OwnersRepository(session)
    cohorts = CohortsRepository(session)
    keys = GatewayKeysRepository(session)
    owner = await owners.create_owner(
        name="Codex",
        surname="Qualification",
        email=f"codex-226b-{unique}@example.org",
    )
    cohort = await cohorts.create_cohort(name=f"codex-226b-{unique}")
    key = await keys.create_gateway_key_record(
        public_key_id=f"codex226b_{unique}",
        token_hash=uuid.uuid4().hex,
        owner_id=owner.id,
        cohort_id=cohort.id,
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(days=30),
        cost_limit_eur=Decimal("50.00"),
        token_limit_total=1_000_000,
        request_limit_total=10_000,
        rate_limit_requests_per_minute=60,
        rate_limit_tokens_per_minute=120_000,
        max_concurrent_requests=4,
        allow_all_models=False,
        allowed_models=["synthetic-codex-model"],
        allow_all_endpoints=False,
        allowed_endpoints=["/v1/responses"],
        metadata_json={
            "responses_policy": _responses_policy(pin, allowed_capabilities),
            "allowed_providers": list(allowed_providers),
        },
    )
    # Pre-existing settled usage consistent with the ledger row seeded below.
    key.cost_used_eur = Decimal("7.250000000")
    key.tokens_used_total = 12_345
    key.requests_used_total = 9
    await session.flush()
    return owner, cohort, key


async def _seed_ledger(
    session: AsyncSession, *, key: object, owner: object, cohort: object, now: datetime
) -> object:
    usage = UsageLedgerRepository(session)
    return await usage.create_success_record(
        request_id=f"req-226b-{uuid.uuid4().hex}",
        gateway_key_id=key.id,
        owner_id=owner.id,
        cohort_id=cohort.id,
        endpoint="/v1/responses",
        provider="synthetic-native",
        started_at=now,
        finished_at=now,
        requested_model="synthetic-codex-model",
        resolved_model="synthetic-upstream",
        streaming=False,
        input_tokens=1_200,
        output_tokens=300,
        total_tokens=1_500,
        cached_tokens=400,
        actual_cost_eur=Decimal("0.007250000"),
        native_currency="EUR",
    )


def _seed_candidates(call_suffix: str) -> tuple[CodexReplayRequestCandidate, ...]:
    return (
        CodexReplayRequestCandidate(
            item_kind="function_call",
            item_id=f"fc_226b_{call_suffix}",
            call_id=f"call_226b_{call_suffix}",
            tool_namespace="mcp__codex_apps__space",
            tool_name="read",
        ),
        CodexReplayRequestCandidate(
            item_kind="reasoning",
            item_id=f"rs_226b_{call_suffix}",
            call_id=None,
            tool_namespace=None,
            tool_name=None,
        ),
    )


async def _seed_replay_refs(
    session: AsyncSession,
    *,
    settings: Settings,
    key: object,
    ledger: object,
    candidates: tuple[CodexReplayRequestCandidate, ...],
    route: object,
    now: datetime,
) -> int:
    service = CodexReplayService(
        repository=CodexReplayReferencesRepository(session),
        settings=settings,
    )
    return await service.persist_validated_references(
        candidates=candidates,
        gateway_key_id=key.id,
        usage_ledger_id=ledger.id,
        source_request_id=ledger.request_id,
        provider=route.provider,
        route_id=route.id,
        upstream_model=route.upstream_model,
        now=now,
    )


_KEY_SNAPSHOT_EXCLUDED = frozenset({"updated_at"})


async def _key_column_snapshot(session: AsyncSession, key_id: uuid.UUID) -> dict[str, object]:
    """Every GatewayKey column plus full metadata, except the client_module pin."""
    row = (
        await session.execute(select(GatewayKey).where(GatewayKey.id == key_id))
    ).scalar_one()
    columns = [
        column.key
        for column in sa_inspect(GatewayKey).columns
        if column.key not in _KEY_SNAPSHOT_EXCLUDED
    ]
    snapshot = {column: getattr(row, column) for column in columns}
    metadata = copy.deepcopy(dict(row.metadata_json))
    policy = metadata.get("responses_policy")
    if isinstance(policy, dict):
        policy.pop("client_module", None)
    snapshot["metadata_json"] = metadata
    return snapshot


async def _stored_pin(session: AsyncSession, key_id: uuid.UUID) -> dict[str, str]:
    row = (
        await session.execute(select(GatewayKey).where(GatewayKey.id == key_id))
    ).scalar_one()
    return dict(row.metadata_json["responses_policy"]["client_module"])


async def _ledger_facts(
    session: AsyncSession, key_id: uuid.UUID
) -> tuple[int, int, int, int, int, Decimal, tuple[object, ...]]:
    rows = list(
        (
            await session.execute(
                select(UsageLedger)
                .where(UsageLedger.gateway_key_id == key_id)
                .order_by(UsageLedger.started_at)
            )
        ).scalars()
    )
    return (
        len(rows),
        sum(row.input_tokens for row in rows),
        sum(row.output_tokens for row in rows),
        sum(row.total_tokens for row in rows),
        sum(row.cached_tokens for row in rows),
        sum((row.actual_cost_eur or Decimal("0")) for row in rows),
        tuple(
            sorted(
                (
                    row.request_id,
                    row.accounting_status,
                    row.success,
                    row.provider,
                    row.endpoint,
                    row.requested_model,
                    row.resolved_model,
                )
                for row in rows
            )
        ),
    )


async def _ref_fingerprints(
    session: AsyncSession, key_id: uuid.UUID
) -> tuple[tuple[object, ...], ...]:
    rows = list(
        (
            await session.execute(
                select(CodexReplayReference)
                .where(CodexReplayReference.gateway_key_id == key_id)
                .order_by(CodexReplayReference.created_at)
            )
        ).scalars()
    )
    return tuple(
        sorted(
            (
                row.item_kind,
                row.item_id_hmac,
                row.call_id_hmac,
                row.provider,
                str(row.route_id),
                row.upstream_model,
                row.hmac_key_version,
                row.expires_at,
            )
            for row in rows
        )
    )


async def _audit_count(session: AsyncSession, key_id: uuid.UUID) -> int:
    return await session.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.entity_id == key_id)
    )


# --- Group A: gateway ownership law against real PostgreSQL -----------------


def _auth_key(row: object) -> AuthenticatedGatewayKey:
    """Authenticated context for a seeded key row, mirroring the API auth mapping."""
    meta = row.metadata_json or {}
    return AuthenticatedGatewayKey(
        gateway_key_id=row.id,
        owner_id=row.owner_id,
        cohort_id=row.cohort_id,
        public_key_id=row.public_key_id,
        status=row.status,
        valid_from=row.valid_from,
        valid_until=row.valid_until,
        allow_all_models=row.allow_all_models,
        allowed_models=tuple(row.allowed_models),
        allow_all_endpoints=row.allow_all_endpoints,
        allowed_endpoints=tuple(row.allowed_endpoints),
        allowed_providers=(
            tuple(meta["allowed_providers"]) if meta.get("allowed_providers") else None
        ),
        cost_limit_eur=row.cost_limit_eur,
        token_limit_total=row.token_limit_total,
        request_limit_total=row.request_limit_total,
        cost_used_eur=row.cost_used_eur or Decimal("0"),
        tokens_used_total=row.tokens_used_total or 0,
        cost_reserved_eur=row.cost_reserved_eur or Decimal("0"),
        tokens_reserved_total=row.tokens_reserved_total or 0,
        rate_limit_policy={
            "requests_per_minute": row.rate_limit_requests_per_minute,
            "tokens_per_minute": row.rate_limit_tokens_per_minute,
            "max_concurrent_requests": row.max_concurrent_requests,
            "window_seconds": None,
        },
        responses_policy=meta.get("responses_policy"),
        key_purpose=getattr(row, "key_purpose", "standard"),
        capability_policy_mode=getattr(row, "capability_policy_mode", "standard"),
    )


def _deny_before_ownership_sentinel(timeline: list[str], name: str):
    def _hook(*args: object, **kwargs: object) -> None:
        timeline.append(name)
        raise AssertionError(f"{name} ran before ownership denial")

    return _hook


def _assert_key_route_consistency(auth_key: AuthenticatedGatewayKey, provider: str) -> None:
    """The seeded key must actually permit the provider the mock route resolves.

    The resolver is mocked in these cases, so the real permission check is
    bypassed; assert fixture consistency instead of hiding a mismatch.
    """
    assert auth_key.allowed_providers is None or provider in auth_key.allowed_providers
    assert "synthetic-codex-model" in auth_key.allowed_models


@pytest.mark.parametrize("output_identity", ["absent", "matching", "mismatch"])
@pytest.mark.asyncio
async def test_group_a_ambiguity_candidate_denied_before_route_without_reference(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    output_identity: str,
) -> None:
    """Positional identity binds the call to its earlier declaration.

    Root ambiguity shape: ``mcp__codex_apps__space.read`` is declared, the
    ID-bearing historical call omits the namespace, and a later approved
    namespace declares another ``read``.  The extracted candidate must hit
    the real PostgreSQL HMAC table (empty for this key) and be denied
    before routing, Redis, quota, or the provider run.
    """
    session = async_test_session
    settings = _replay_settings()
    _, _, key = await _seed_key(
        session, pin=_pin(_REV16_VERSION, _REV16_DIGEST), allowed_providers=("local-coding",)
    )
    auth_key = _auth_key(key)
    _assert_key_route_consistency(auth_key, "local-coding")

    body = base_model()
    body["model"] = "synthetic-codex-model"
    body["store"] = False
    body["input"] = [
        decl(ns("mcp__codex_apps__space", fn("read")), item_id="d1"),
        call("read", "call-1", id_="fc-1"),
        decl(ns("mcp__codex_apps__space2", fn("read")), item_id="d2"),
        out("call-1"),
    ]
    if output_identity != "absent":
        body["input"][-1].update(
            name="read",
            namespace=(
                "mcp__codex_apps__space" if output_identity == "matching"
                else "mcp__codex_apps__space2"
            ),
        )

    timeline: list[str] = []
    extracted: list[CodexReplayRequestCandidate] = []
    real_verify = responses_gateway._verify_owned_codex_replay_references

    async def _record_and_verify(**kwargs: object) -> object:
        extracted.extend(kwargs.get("candidates") or ())
        return await real_verify(**kwargs)

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway, "_verify_owned_codex_replay_references", _record_and_verify
    )
    monkeypatch.setattr(
        responses_gateway,
        "_resolve_responses_route",
        _deny_before_ownership_sentinel(timeline, "route"),
    )
    monkeypatch.setattr(
        responses_gateway,
        "_reserve_redis_rate_limit",
        _deny_before_ownership_sentinel(timeline, "redis"),
    )
    monkeypatch.setattr(
        responses_gateway,
        "_reserve_responses_quota",
        _deny_before_ownership_sentinel(timeline, "quota"),
    )
    monkeypatch.setattr(
        responses_gateway,
        "get_provider_adapter",
        _deny_before_ownership_sentinel(timeline, "provider"),
    )

    before_reservations = await session.scalar(
        select(func.count()).select_from(QuotaReservation)
    )
    before_ledger = await session.scalar(select(func.count()).select_from(UsageLedger))

    with pytest.raises(OpenAICompatibleError) as exc_info:
        await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body),
            authenticated_key=auth_key,
            settings=settings,
        )

    error = exc_info.value
    if output_identity == "mismatch":
        assert error.status_code == 400
        assert error.code == "responses_codex_tool_roundtrip_invalid"
        assert error.param == "input[3].namespace"
        assert extracted == []
    else:
        assert error.status_code == 404
        assert error.code == "responses_codex_replay_reference_not_found"
    # The positional identity must survive the later same-name namespace:
    # exactly one call candidate, bound to the earlier declaration.
    calls = [c for c in extracted if c.item_kind in ("function_call", "custom_tool_call")]
    if output_identity != "mismatch":
        assert len(calls) == 1
        candidate = calls[0]
        assert (candidate.tool_namespace, candidate.tool_name, candidate.call_id) == (
            "mcp__codex_apps__space",
            "read",
            "call-1",
        )
        assert candidate.item_id == "fc-1"
    # Ownership denial precedes every later side effect.
    assert timeline == []
    after_reservations = await session.scalar(
        select(func.count()).select_from(QuotaReservation)
    )
    after_ledger = await session.scalar(select(func.count()).select_from(UsageLedger))
    assert after_reservations == before_reservations
    assert after_ledger == before_ledger


# Static-identity Local Coding route contract (no real deployment).
_LOCAL_CODING_STATIC_CAPS = {
    "local_coding": {
        "contract_version": "local-coding-v1",
        "route_name": "vision",
        "tool_policy_version": "responses-tool-policy-v1",
        "identity_mode": "static",
        "replay_mode": "process_local_inclusive_horizon_fail_closed",
        "deployment_mode": "single_worker",
        "clock_skew_seconds": 60,
        "replay_ttl_seconds": 60,
    }
}

# Valid positive Responses capability metadata: the Codex grants that the
# selected rev-16 request shape actually requests are explicit.
_CODEX_RESPONSES_CAPS = {
    "text": True,
    "stateless": True,
    "streaming": True,
    "codex_request_envelope": True,
    "codex_client_tools": True,
    "codex_streaming_tool_events": True,
}

# The public model requested by the positive/negative bodies below; the
# seeded key allows exactly it and the probe routes resolve it.
_GATE_PUBLIC_MODEL = "synthetic-codex-model"


def _local_coding_route(route_id: uuid.UUID, resolved_model: str = "synthetic-upstream"):
    """Static-identity Local Coding route row compatible with the rev-16 pair."""
    return SimpleNamespace(
        provider="local-coding",
        provider_kind="openai_compatible",
        provider_base_url="http://127.0.0.1:18031/v1",
        provider_api_key_env_var="LOCAL_CODING_SERVICE_TOKEN",
        provider_timeout_seconds=10,
        provider_max_retries=0,
        route_id=route_id,
        resolved_model=resolved_model,
        requested_model=_GATE_PUBLIC_MODEL,
        route_match_type="exact",
        route_pattern=_GATE_PUBLIC_MODEL,
        priority=1,
        supports_streaming=True,
        capabilities={
            "responses": dict(_CODEX_RESPONSES_CAPS),
            **_LOCAL_CODING_STATIC_CAPS,
        },
    )


def _gate_route_resolver(probe):
    """Resolver stub that mocks ONLY route selection.

    It returns the pre-selected probe but runs the EXISTING
    ``enforce_responses_route_capabilities`` gate with the actual requested
    flags the gateway passed, using the existing policy-error conversion, so
    a fixture with missing grants fails exactly as the real resolver would.
    """

    async def _resolve(**kwargs: object):
        try:
            enforce_responses_route_capabilities(
                route_capabilities=probe.capabilities,
                streaming_requested=bool(kwargs.get("streaming_requested", False)),
                route_supports_streaming=probe.supports_streaming,
                json_mode_requested=kwargs.get("text_format_type") == TEXT_FORMAT_JSON_OBJECT,
                structured_output_requested=kwargs.get("text_format_type") == TEXT_FORMAT_JSON_SCHEMA,
                function_tools_requested=bool(kwargs.get("function_tools_requested", False)),
                custom_tools_requested=bool(kwargs.get("custom_tools_requested", False)),
                image_input_requested=bool(kwargs.get("image_input_requested", False)),
                file_input_requested=bool(kwargs.get("file_input_requested", False)),
                input_token_count_requested=bool(kwargs.get("input_token_count_requested", False)),
                stored_responses_requested=bool(kwargs.get("stored_responses_requested", False)),
                previous_response_id_requested=bool(kwargs.get("previous_response_id_requested", False)),
                compact_requested=bool(kwargs.get("compact_requested", False)),
                conversations_requested=bool(kwargs.get("conversations_requested", False)),
                codex_request_envelope_requested=bool(kwargs.get("codex_request_envelope_requested", False)),
                codex_client_tools_requested=bool(kwargs.get("codex_client_tools_requested", False)),
                codex_streaming_tool_events_requested=bool(kwargs.get("codex_streaming_tool_events_requested", False)),
                codex_encrypted_reasoning_replay_requested=bool(kwargs.get("codex_encrypted_reasoning_replay_requested", False)),
                codex_extended_limits_requested=bool(kwargs.get("codex_extended_limits_requested", False)),
                codex_compaction_requested=bool(kwargs.get("codex_compaction_requested", False)),
            )
        except RequestPolicyError as exc:
            raise openai_error_from_request_policy_error(exc) from exc
        return probe

    return _resolve


async def _seed_owned_reference(
    session: AsyncSession,
    *,
    settings: Settings,
    suffix: str,
    provider: str = "local-coding",
) -> tuple[object, object]:
    """Seed owner/cohort/key/ledger/route plus matching HMAC references."""
    now = datetime.now(UTC)
    owner, cohort, key = await _seed_key(
        session,
        pin=_pin(_REV16_VERSION, _REV16_DIGEST),
        allowed_providers=(provider,),
    )
    ledger = await _seed_ledger(session, key=key, owner=owner, cohort=cohort, now=now)
    route = await ModelRoutesRepository(session).create_model_route(
        requested_model=f"codex-226b-{uuid.uuid4().hex}",
        provider=provider,
        upstream_model="synthetic-upstream",
        endpoint="/v1/responses",
    )
    persisted = await _seed_replay_refs(
        session,
        settings=settings,
        key=key,
        ledger=ledger,
        candidates=_seed_candidates(suffix),
        route=route,
        now=now,
    )
    assert persisted == len(_seed_candidates(suffix))
    return key, route


@pytest.mark.parametrize("interleaved_user", [False, True])
@pytest.mark.asyncio
async def test_group_a_other_key_reference_denied_before_route(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    interleaved_user: bool,
) -> None:
    """A matching HMAC row owned by another key still denies (404) the caller.

    The candidate is extracted from the real gateway flow and must be looked
    up in real PostgreSQL rows: the only matching reference belongs to a
    different gateway key, so ownership must deny before any later hook.
    """
    session = async_test_session
    settings = _replay_settings()
    now = datetime.now(UTC)
    suffix = uuid.uuid4().hex[:12]

    # The authenticated key owns no replay references at all.
    _, _, key = await _seed_key(
        session, pin=_pin(_REV16_VERSION, _REV16_DIGEST), allowed_providers=("local-coding",)
    )
    auth_key = _auth_key(key)
    _assert_key_route_consistency(auth_key, "local-coding")

    # The only matching references belong to a different key.
    forger_owner, forger_cohort, forger_key = await _seed_key(
        session,
        pin=_pin(_REV16_VERSION, _REV16_DIGEST),
        allowed_providers=("synthetic-native",),
    )
    forger_ledger = await _seed_ledger(
        session, key=forger_key, owner=forger_owner, cohort=forger_cohort, now=now
    )
    forger_route = await ModelRoutesRepository(session).create_model_route(
        requested_model=f"codex-226b-{uuid.uuid4().hex}",
        provider="synthetic-native",
        upstream_model="synthetic-upstream",
        endpoint="/v1/responses",
    )
    persisted = await _seed_replay_refs(
        session,
        settings=settings,
        key=forger_key,
        ledger=forger_ledger,
        candidates=_seed_candidates(suffix),
        route=forger_route,
        now=now,
    )
    assert persisted == len(_seed_candidates(suffix))

    body = base_model()
    body["model"] = "synthetic-codex-model"
    body["store"] = False
    body["input"] = [
        decl(ns("mcp__codex_apps__space", fn("read")), item_id="d1"),
        call("read", f"call_226b_{suffix}", id_=f"fc_226b_{suffix}"),
        {**out(f"call_226b_{suffix}"), "name": "read", "namespace": "mcp__codex_apps__space"},
    ]
    if interleaved_user:
        body["input"].insert(2, user("synthetic interruption"))

    timeline: list[str] = []
    extracted: list[CodexReplayRequestCandidate] = []
    real_verify = responses_gateway._verify_owned_codex_replay_references

    async def _record_and_verify(**kwargs: object) -> object:
        extracted.extend(kwargs.get("candidates") or ())
        return await real_verify(**kwargs)

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway, "_verify_owned_codex_replay_references", _record_and_verify
    )
    for name in ("_resolve_responses_route", "_reserve_redis_rate_limit", "_reserve_responses_quota"):
        monkeypatch.setattr(
            responses_gateway, name, _deny_before_ownership_sentinel(timeline, name)
        )
    monkeypatch.setattr(
        responses_gateway,
        "get_provider_adapter",
        _deny_before_ownership_sentinel(timeline, "get_provider_adapter"),
    )

    with pytest.raises(OpenAICompatibleError) as exc_info:
        await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body),
            authenticated_key=auth_key,
            settings=settings,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.code == "responses_codex_replay_reference_not_found"
    calls = [c for c in extracted if c.item_kind in ("function_call", "custom_tool_call")]
    assert len(calls) == 1
    assert (calls[0].tool_namespace, calls[0].tool_name, calls[0].call_id) == (
        "mcp__codex_apps__space",
        "read",
        f"call_226b_{suffix}",
    )
    assert timeline == []


@pytest.mark.asyncio
async def test_group_a_owned_tool_on_another_route_reaches_normal_quota_admission(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Owned tool history can select another route without authorizing execution."""
    session = async_test_session
    settings = _replay_settings()
    suffix = uuid.uuid4().hex[:12]

    key, owned_route = await _seed_owned_reference(session, settings=settings, suffix=suffix)
    auth_key = _auth_key(key)
    _assert_key_route_consistency(auth_key, "local-coding")

    body = base_model()
    body["model"] = "synthetic-codex-model"
    body["store"] = False
    body["input"] = [
        decl(ns("mcp__codex_apps__space", fn("read")), item_id="d1"),
        call("read", f"call_226b_{suffix}", id_=f"fc_226b_{suffix}"),
        out(f"call_226b_{suffix}"),
    ]

    timeline: list[str] = []

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway,
        "_resolve_responses_route",
        _gate_route_resolver(_local_coding_route(uuid.uuid4())),  # not the owned route
    )
    for name in ("_reserve_responses_quota",):
        monkeypatch.setattr(
            responses_gateway, name, _deny_before_ownership_sentinel(timeline, name)
        )
    monkeypatch.setattr(
        responses_gateway,
        "get_provider_adapter",
        _deny_before_ownership_sentinel(timeline, "get_provider_adapter"),
    )

    with pytest.raises(AssertionError, match="_reserve_responses_quota"):
        await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body),
            authenticated_key=auth_key,
            settings=settings,
        )

    assert timeline == ["_reserve_responses_quota"]


@pytest.mark.parametrize("route_changed", [False, True])
@pytest.mark.asyncio
async def test_group_a_idless_owned_candidate_passes_deferred_verification(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    route_changed: bool,
) -> None:
    """An ID-less call owned by the key passes deferred call-id verification.

    The reference row was persisted with an item id; the request omits the
    id, so only the real PostgreSQL call-id HMAC lookup can authorize it.
    Verification is deferred until after local route resolution and then
    succeeds, letting the flow reach quota admission.
    """
    session = async_test_session
    settings = Settings(
        APP_ENV="development",
        TOKEN_HMAC_SECRET=_HMAC_SECRET,
        ACTIVE_HMAC_KEY_VERSION="1",
        CODEX_REPLAY_REFERENCE_TTL_SECONDS=_TTL_SECONDS,
        ENABLE_REDIS_RATE_LIMITS=False,
    )
    suffix = uuid.uuid4().hex[:12]

    key, owned_route = await _seed_owned_reference(session, settings=settings, suffix=suffix)
    auth_key = _auth_key(key)
    _assert_key_route_consistency(auth_key, "local-coding")

    body = base_model()
    body["model"] = "synthetic-codex-model"
    body["store"] = False
    body["input"] = [
        decl(ns("mcp__codex_apps__space", fn("read")), item_id="d1"),
        call("read", f"call_226b_{suffix}"),  # ID omitted
        out(f"call_226b_{suffix}"),
    ]

    timeline: list[str] = []

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway,
        "_resolve_responses_route",
        _gate_route_resolver(_local_coding_route(uuid.uuid4() if route_changed else owned_route.id)),
    )
    monkeypatch.setattr(
        responses_gateway,
        "_reserve_responses_quota",
        _deny_before_ownership_sentinel(timeline, "_reserve_responses_quota"),
    )
    monkeypatch.setattr(
        responses_gateway,
        "get_provider_adapter",
        _deny_before_ownership_sentinel(timeline, "get_provider_adapter"),
    )

    with pytest.raises(AssertionError, match="_reserve_responses_quota"):
        await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body),
            authenticated_key=auth_key,
            settings=settings,
        )

    # Ownership (deferred, ID-less, real PG) passed; the flow reached quota
    # admission and no provider hook ran.
    assert timeline == ["_reserve_responses_quota"]


@pytest.mark.parametrize("mode", ["unowned", "other-key"])
@pytest.mark.parametrize("interleaved_user", [False, True])
@pytest.mark.asyncio
async def test_group_a_idless_negatives_denied_before_quota_and_provider(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    interleaved_user: bool,
) -> None:
    """ID-less deferred verification still denies unowned and other-key calls.

    The call omits its item id, so only the deferred call-id HMAC lookup on
    real PostgreSQL rows can authorize it.  Every denial variant must land
    before quota reservation and before any provider hook.
    """
    session = async_test_session
    settings = _group_b_settings()
    suffix = uuid.uuid4().hex[:12]

    if mode == "unowned":
        _, _, key = await _seed_key(
            session,
            pin=_pin(_REV16_VERSION, _REV16_DIGEST),
            allowed_providers=("local-coding",),
        )
        probe_route_id = uuid.uuid4()
        expected_code = "responses_codex_replay_reference_not_found"
    elif mode == "other-key":
        now = datetime.now(UTC)
        _, _, key = await _seed_key(
            session,
            pin=_pin(_REV16_VERSION, _REV16_DIGEST),
            allowed_providers=("local-coding",),
        )
        # The only matching call-id reference belongs to a different key.
        forger_owner, forger_cohort, forger_key = await _seed_key(
            session,
            pin=_pin(_REV16_VERSION, _REV16_DIGEST),
            allowed_providers=("local-coding",),
        )
        forger_ledger = await _seed_ledger(
            session, key=forger_key, owner=forger_owner, cohort=forger_cohort, now=now
        )
        forger_route = await ModelRoutesRepository(session).create_model_route(
            requested_model=f"codex-226b-{uuid.uuid4().hex}",
            provider="local-coding",
            upstream_model="synthetic-upstream",
            endpoint="/v1/responses",
        )
        persisted = await _seed_replay_refs(
            session,
            settings=settings,
            key=forger_key,
            ledger=forger_ledger,
            candidates=_seed_candidates(suffix),
            route=forger_route,
            now=now,
        )
        assert persisted == len(_seed_candidates(suffix))
        probe_route_id = forger_route.id
        expected_code = "responses_codex_replay_reference_not_found"
    else:
        raise AssertionError("Unexpected ownership-negative mode")

    auth_key = _auth_key(key)
    _assert_key_route_consistency(auth_key, "local-coding")

    body = base_model()
    body["model"] = "synthetic-codex-model"
    body["store"] = False
    body["input"] = [
        decl(ns("mcp__codex_apps__space", fn("read")), item_id="d1"),
        call("read", f"call_226b_{suffix}"),  # ID omitted
        out(f"call_226b_{suffix}"),
    ]
    if interleaved_user:
        body["input"].insert(2, user("synthetic interruption"))

    timeline: list[str] = []

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway,
        "_resolve_responses_route",
        _gate_route_resolver(_local_coding_route(probe_route_id)),
    )
    monkeypatch.setattr(
        responses_gateway,
        "_reserve_responses_quota",
        _deny_before_ownership_sentinel(timeline, "quota"),
    )
    monkeypatch.setattr(
        responses_gateway,
        "get_provider_adapter",
        _deny_before_ownership_sentinel(timeline, "provider"),
    )

    with pytest.raises(OpenAICompatibleError) as exc_info:
        await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body),
            authenticated_key=auth_key,
            settings=settings,
        )

    assert exc_info.value.code == expected_code
    if expected_code == "responses_codex_replay_reference_not_found":
        assert exc_info.value.status_code == 404
    # Denial precedes quota reservation and the provider hook.
    assert timeline == []


# --- Group B: real codec boundary -> real PostgreSQL settlement -------------

_GROUP_B_PROVIDER = "local-coding"
_GROUP_B_UPSTREAM_MODEL = "synthetic-upstream"
_GROUP_B_SERVICE_TOKEN = "synthetic-upstream-service-token-226b-0123456789"
_GROUP_B_INPUT_PRICE = Decimal("2.00")
_GROUP_B_OUTPUT_PRICE = Decimal("8.00")


def _group_b_settings() -> Settings:
    return Settings(
        APP_ENV="development",
        TOKEN_HMAC_SECRET=_HMAC_SECRET,
        ACTIVE_HMAC_KEY_VERSION="1",
        CODEX_REPLAY_REFERENCE_TTL_SECONDS=_TTL_SECONDS,
        ENABLE_REDIS_RATE_LIMITS=False,
    )


def _group_b_body() -> dict:
    # Empty catalog (no tool declaration, no historical call): the positional
    # lifecycle mode is still active, so codec transports run in explicit
    # lifecycle mode and the core output guard sees the final active set.
    body = base_model()
    body["model"] = "synthetic-codex-model"
    body["store"] = False
    body["input"] = [user("bounded")]
    return body


def _wire_transport(output_items: list, usage: dict) -> httpx.AsyncClient:
    return _wire_transport_captured(output_items, usage)


def _wire_transport_captured(
    output_items: list, usage: dict, captured: dict | None = None
) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured["request_json"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"id": "resp-226b", "output": output_items, "usage": usage},
            headers={"content-type": "application/json"},
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _collect_tool_names(tools: object) -> set[str]:
    names: set[str] = set()
    if not isinstance(tools, list):
        return names
    for entry in tools:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "namespace" and isinstance(entry.get("tools"), list):
            names |= _collect_tool_names(entry["tools"])
        if isinstance(entry.get("name"), str):
            names.add(entry["name"])
    return names


async def _seed_group_b_world(
    session: AsyncSession, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> AuthenticatedGatewayKey:
    """rev-16 key + real EUR pricing + owned local-coding route probe."""
    _, _, key = await _seed_key(
        session,
        pin=_pin(_REV16_VERSION, _REV16_DIGEST),
        allowed_providers=(_GROUP_B_PROVIDER,),
    )
    await PricingRulesRepository(session).create_pricing_rule(
        provider=_GROUP_B_PROVIDER,
        upstream_model=_GROUP_B_UPSTREAM_MODEL,
        valid_from=datetime.now(UTC) - timedelta(minutes=1),
        endpoint="/v1/responses",
        currency="EUR",
        input_price_per_1m=_GROUP_B_INPUT_PRICE,
        output_price_per_1m=_GROUP_B_OUTPUT_PRICE,
    )
    route = await ModelRoutesRepository(session).create_model_route(
        requested_model=f"codex-226b-{uuid.uuid4().hex}",
        provider=_GROUP_B_PROVIDER,
        upstream_model=_GROUP_B_UPSTREAM_MODEL,
        endpoint="/v1/responses",
    )

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway,
        "_resolve_responses_route",
        _gate_route_resolver(_local_coding_route(route.id, _GROUP_B_UPSTREAM_MODEL)),
    )
    return _auth_key(key)


async def _group_b_settlement_facts(session: AsyncSession, key_id: uuid.UUID):
    ledger_facts = await _ledger_facts(session, key_id)
    key_row = await session.get(GatewayKey, key_id)
    reservations = list(
        (
            await session.execute(
                select(QuotaReservation)
                .where(QuotaReservation.gateway_key_id == key_id)
                .order_by(QuotaReservation.created_at)
            )
        ).scalars()
    )
    replay_refs = await session.scalar(
        select(func.count())
        .select_from(CodexReplayReference)
        .where(CodexReplayReference.gateway_key_id == key_id)
    )
    return (
        ledger_facts,
        (key_row.tokens_used_total, key_row.requests_used_total, key_row.cost_used_eur),
        len(reservations),
        reservations,
        replay_refs,
    )


@pytest.mark.parametrize(
    "adapter_kind",
    ["native-vllm", "configured-native-vllm", "configured-portable"],
)
@pytest.mark.asyncio
async def test_group_b_codec_rejection_settles_usage_once_then_refuses(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    adapter_kind: str,
) -> None:
    """Removed-wire-tool refusal at the real adapter codec boundary.

    The underlying HTTP transport is mocked; the adapter codec parses the
    genuine wire response, rejects the removed tool, and keeps the parsed
    usage.  The gateway settles that usage exactly once in PostgreSQL and
    only then refuses with the fixed safe code (no release, no denied
    replay references).
    """
    session = async_test_session
    settings = _group_b_settings()
    auth_key = await _seed_group_b_world(session, settings, monkeypatch)
    key_id = auth_key.gateway_key_id

    portable = adapter_kind == "configured-portable"
    wire_name = vllm_wire_name("functions", "removed", portable_names=portable)
    client = _wire_transport(
        [{"type": "function_call", "name": wire_name, "arguments": "{}"}],
        {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
    )
    if adapter_kind == "native-vllm":
        adapter = LocalCodingVLLMAdapter(
            settings,
            route_capabilities=VLLM_CAPS,
            api_key=_GROUP_B_SERVICE_TOKEN,
            http_client=client,
        )
    elif adapter_kind == "configured-native-vllm":
        adapter = ConfiguredUpstreamLLMAdapter(
            settings,
            route_capabilities=upstream_route_capabilities("native-vllm-v1"),
            api_key=_GROUP_B_SERVICE_TOKEN,
            http_client=client,
        )
    else:
        adapter = ConfiguredUpstreamLLMAdapter(
            settings,
            route_capabilities=upstream_route_capabilities("responses-functions-v1"),
            api_key=_GROUP_B_SERVICE_TOKEN,
            http_client=client,
        )
    monkeypatch.setattr(
        responses_gateway, "get_provider_adapter", lambda route, cfg: adapter
    )

    before = await _group_b_settlement_facts(session, key_id)

    with pytest.raises(OpenAICompatibleError) as exc_info:
        await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(_group_b_body()),
            authenticated_key=auth_key,
            settings=settings,
        )

    error = exc_info.value
    assert error.status_code == 502
    assert error.code == "vllm_tool_protocol_invalid"

    after = await _group_b_settlement_facts(session, key_id)
    expected_cost = (
        Decimal(7) * _GROUP_B_INPUT_PRICE + Decimal(3) * _GROUP_B_OUTPUT_PRICE
    ) / Decimal(1_000_000)
    # The actual parsed wire usage was settled exactly once.
    assert after[0][0] == before[0][0] + 1
    assert after[0][1] == before[0][1] + 7
    assert after[0][2] == before[0][2] + 3
    assert after[0][3] == before[0][3] + 10
    assert after[0][5] == before[0][5] + expected_cost
    # Key counters moved exactly once by the same amounts.
    assert after[1][0] == before[1][0] + 10
    assert after[1][1] == before[1][1] + 1
    assert after[1][2] == before[1][2] + expected_cost
    # The reservation was finalized, never released.
    assert after[2] == before[2] + 1
    reservation = after[3][-1]
    assert reservation.status == "finalized"
    assert reservation.finalized_at is not None
    assert reservation.released_at is None
    # The denied output produced no replay references.
    assert after[4] == before[4]
    await client.aclose()


@pytest.mark.parametrize("client_context", [False, True])
@pytest.mark.asyncio
async def test_group_b_preserve_passthrough_settles_success(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    client_context: bool,
) -> None:
    """The preserve profile has no codec: the wire response passes through.

    A compliant assistant message is returned to the client with real
    PostgreSQL settlement; nothing is refused or released.
    """
    session = async_test_session
    settings = _group_b_settings()
    auth_key = await _seed_group_b_world(session, settings, monkeypatch)
    key_id = auth_key.gateway_key_id

    client = _wire_transport(
        [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "bounded"}],
            }
        ],
        {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
    )
    adapter = ConfiguredUpstreamLLMAdapter(
        settings,
        route_capabilities=upstream_route_capabilities("responses-passthrough-v1"),
        api_key=_GROUP_B_SERVICE_TOKEN,
        http_client=client,
    )
    monkeypatch.setattr(
        responses_gateway, "get_provider_adapter", lambda route, cfg: adapter
    )

    before = await _group_b_settlement_facts(session, key_id)

    body = _group_b_body()
    if client_context:
        body["input"] = [{
            "type": "function_call_output", "name": "runtime_context",
            "namespace": "agent", "output": "synthetic standalone context",
        }]
    response = await handle_response_create(
        payload=ResponsesCreateRequest.model_validate(body),
        authenticated_key=auth_key,
        settings=settings,
    )

    assert response.status_code == 200
    content = json.loads(response.body)
    assert content["output"] == [
        {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "bounded"}],
        }
    ]

    after = await _group_b_settlement_facts(session, key_id)
    expected_cost = (
        Decimal(4) * _GROUP_B_INPUT_PRICE + Decimal(2) * _GROUP_B_OUTPUT_PRICE
    ) / Decimal(1_000_000)
    assert after[0][0] == before[0][0] + 1
    assert after[0][1] == before[0][1] + 4
    assert after[0][2] == before[0][2] + 2
    assert after[0][3] == before[0][3] + 6
    assert after[0][5] == before[0][5] + expected_cost
    assert after[1][0] == before[1][0] + 6
    assert after[1][1] == before[1][1] + 1
    assert after[1][2] == before[1][2] + expected_cost
    assert after[2] == before[2] + 1
    assert after[3][-1].status == "finalized"
    assert after[4] == before[4]
    await client.aclose()


# --- Group B extension: owned nonempty history -> full gateway workflow -----

_ALL_CODEX_CAPS = (
    "codex_request_envelope",
    "codex_client_tools",
    "codex_streaming_tool_events",
)


async def _seed_owned_history_world(
    session: AsyncSession,
    *,
    settings: Settings,
    provider: str,
    allowed_capabilities: tuple[str, ...],
    historical_other_route: bool = False,
) -> tuple[object, object]:
    """Seed the consistent rev-16 world for the owned-history workflow.

    The public model the body requests is the one the seeded key allows, the
    selected route serves it from the allowed provider, complete synthetic EUR
    pricing exists for quota admission, and the exact historical identity
    (fc-1 / call-1 / functions.read) is HMAC-owned by the key. The historical
    reference can optionally originate on a different provider/model route.
    """
    owner, cohort, key = await _seed_key(
        session,
        pin=_pin(_REV16_VERSION, _REV16_DIGEST),
        allowed_providers=(provider,),
        allowed_capabilities=allowed_capabilities,
    )
    now = datetime.now(UTC)
    ledger = await _seed_ledger(session, key=key, owner=owner, cohort=cohort, now=now)
    route = await ModelRoutesRepository(session).create_model_route(
        requested_model=_GATE_PUBLIC_MODEL,
        provider=provider,
        upstream_model=_GROUP_B_UPSTREAM_MODEL,
        endpoint="/v1/responses",
    )
    await PricingRulesRepository(session).create_pricing_rule(
        provider=provider,
        upstream_model=_GROUP_B_UPSTREAM_MODEL,
        valid_from=now - timedelta(minutes=1),
        endpoint="/v1/responses",
        currency="EUR",
        input_price_per_1m=_GROUP_B_INPUT_PRICE,
        output_price_per_1m=_GROUP_B_OUTPUT_PRICE,
    )
    candidates = (
        CodexReplayRequestCandidate(
            item_kind="function_call",
            item_id="fc-1",
            call_id="call-1",
            tool_namespace="functions",
            tool_name="read",
        ),
    )
    source_route = route
    if historical_other_route:
        source_route = await ModelRoutesRepository(session).create_model_route(
            requested_model="historical-model-" + uuid.uuid4().hex,
            provider="historical-provider",
            upstream_model="historical-upstream",
            endpoint="/v1/responses",
        )
    persisted = await _seed_replay_refs(
        session, settings=settings, key=key, ledger=ledger, candidates=candidates,
        route=source_route, now=now,
    )
    assert persisted == 1
    return key, route


# Every success kind carries the SAME removed historical tool: the completed
# call (fc-1/call-1/functions.read) is HMAC-owned, the validated removal
# notice is compiled out BEFORE placement (so the history is representable in
# every placement mode), and the second additional_tools declaration is the
# current-kept update.  kind -> provider, upstream profile id or None, adapter
# family, historical call wire name, current kept wire name, and the expected
# historical-call namespace on the provider wire (explicit for preserve
# transports, absent because codecs carry the identity in the wire name).
_SUCCESS_KINDS = {
    "configured-preserve-order": SimpleNamespace(
        provider="synthetic-preserve-order",
        profile_id="responses-passthrough-v1",
        adapter="upstream",
        removed_name="read",
        kept_name="kept",
        namespace="functions",
    ),
    "local-preserve": SimpleNamespace(
        provider="local-coding",
        profile_id=None,
        adapter="local",
        removed_name="read",
        kept_name="kept",
        namespace="functions",
    ),
    "vllm": SimpleNamespace(
        provider="local-coding-vLLM",
        profile_id=None,
        adapter="vllm",
        removed_name=vllm_wire_name("functions", "read", portable_names=False),
        kept_name=vllm_wire_name("functions", "kept", portable_names=False),
        namespace=None,
    ),
    "llama-preserve": SimpleNamespace(
        provider="synthetic-llama",
        profile_id="llama-cpp-qwen-v1",
        adapter="upstream",
        removed_name="read",
        kept_name="kept",
        namespace="functions",
    ),
    "configured-native": SimpleNamespace(
        provider="synthetic-native-vllm",
        profile_id="native-vllm-v1",
        adapter="upstream",
        removed_name=vllm_wire_name("functions", "read", portable_names=False),
        kept_name=vllm_wire_name("functions", "kept", portable_names=False),
        namespace=None,
    ),
    "configured-portable": SimpleNamespace(
        provider="synthetic-portable",
        profile_id="responses-functions-v1",
        adapter="upstream",
        removed_name=vllm_wire_name("functions", "read", portable_names=True),
        kept_name=vllm_wire_name("functions", "kept", portable_names=True),
        namespace=None,
    ),
}

_SUCCESS_USAGE = {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}


@pytest.mark.parametrize("profile_id", ["responses-passthrough-v1", "native-vllm-v1"])
@pytest.mark.parametrize("stream_shape", ["complete", "sparse", "direct-repair"])
@pytest.mark.asyncio
async def test_plain_text_stream_under_revision16_uses_no_tool_authority_and_settles(
    async_test_session: AsyncSession, rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch, profile_id: str, stream_shape: str,
) -> None:
    """Affected key-profile path, real adapter/PG accounting, mocked provider SSE."""
    session = async_test_session
    settings = _group_b_settings()
    provider = "synthetic-ordinary-" + profile_id
    key, route = await _seed_owned_history_world(
        session, settings=settings, provider=provider, allowed_capabilities=_ALL_CODEX_CAPS,
    )
    auth_key = _auth_key(key)
    caps = {**upstream_route_capabilities(profile_id), "responses": _CODEX_RESPONSES_CAPS}
    probe = _route_probe(route.id, provider, caps)
    events = {"complete": text_events, "sparse": sparse_events,
              "direct-repair": direct_repair_events}[stream_shape]()
    total_tokens = events[-1]["response"]["usage"]["total_tokens"]
    captured = []

    class WireStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for event in events:
                yield ("data: " + json.dumps(event) + "\n\n").encode()

    def transport(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=WireStream())

    client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
    adapter = ConfiguredUpstreamLLMAdapter(
        settings, route_capabilities=upstream_route_capabilities(profile_id),
        api_key=_GROUP_B_SERVICE_TOKEN, http_client=client,
    )

    async def db_session(request=None):
        yield session

    monkeypatch.setattr(responses_gateway, "_get_db_session_after_auth_header_check", db_session)
    monkeypatch.setattr(responses_gateway, "_resolve_responses_route", _gate_route_resolver(probe))
    monkeypatch.setattr(responses_gateway, "get_provider_adapter", lambda route, cfg: adapter)
    profiles = []
    real_validator = responses_gateway.ResponsesStreamEventValidator

    def observe_profile(profile):
        profiles.append(profile)
        return real_validator(profile)

    monkeypatch.setattr(responses_gateway, "ResponsesStreamEventValidator", observe_profile)
    before = await _group_b_settlement_facts(session, auth_key.gateway_key_id)
    body = {**_group_b_body(), "stream": True, "reasoning": {"effort": "low"}}
    if stream_shape == "direct-repair":
        body["max_output_tokens"] = 256
    try:
        response = await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body), authenticated_key=auth_key,
            settings=settings,
        )
        wire = "".join([chunk.decode() if isinstance(chunk, bytes) else chunk
                        async for chunk in response.body_iterator])
        observed = [json.loads(line[6:]) for line in wire.splitlines() if line.startswith("data: {")]
        assert observed == events
        assert len(captured) == 1 and not captured[0].get("tools")
        assert len(profiles) == 1
        assert profiles[0].text_lifecycle_events
        assert not profiles[0].codex_streaming_tool_events
        assert not profiles[0].codex_reasoning_events
        assert not profiles[0].codex_encrypted_reasoning_replay
        assert not profiles[0].declared_client_tools
        after = await _group_b_settlement_facts(session, auth_key.gateway_key_id)
        assert after[0][0] == before[0][0] + 1
        assert after[0][3] == before[0][3] + total_tokens
        assert after[1][0] == before[1][0] + total_tokens
        assert after[1][1] == before[1][1] + 1
        assert after[2] == before[2] + 1
        assert after[3][-1].status == "finalized"
        assert after[4] == before[4]  # No ordinary message/reasoning replay references.
    finally:
        await client.aclose()


_SUCCESS_OUTPUT = [
    {
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": "bounded"}],
    }
]


def _success_items() -> list:
    return [
        decl(ns("functions", fn("read"), fn("kept")), item_id="d1"),
        call("read", "call-1", id_="fc-1"),
        out("call-1"),
        notice(tools={("functions", "read")}),
        decl(ns("functions", fn("kept")), item_id="d2"),
        user("bounded"),
    ]


def _route_probe(route_id: uuid.UUID, provider: str, capabilities: dict):
    return SimpleNamespace(
        provider=provider,
        provider_kind="openai_compatible",
        provider_base_url="http://127.0.0.1:18031/v1",
        provider_api_key_env_var="UPSTREAM_SERVICE_TOKEN",
        provider_timeout_seconds=10,
        provider_max_retries=0,
        route_id=route_id,
        resolved_model="synthetic-upstream",
        requested_model=_GATE_PUBLIC_MODEL,
        route_match_type="exact",
        route_pattern=_GATE_PUBLIC_MODEL,
        priority=1,
        supports_streaming=True,
        capabilities=capabilities,
    )


@pytest.mark.parametrize("kind", sorted(_SUCCESS_KINDS))
@pytest.mark.parametrize("historical_other_route", [False, True])
@pytest.mark.parametrize(
    "output_identity,interleaved_user", [(False, False), (True, False), (False, True)]
)
@pytest.mark.asyncio
async def test_group_b_owned_history_success_settles_through_real_workflow(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    historical_other_route: bool,
    output_identity: bool,
    interleaved_user: bool,
) -> None:
    """Every adapter family replays the same removed owned history.

    All five kinds carry the same removed historical tool plus the second
    additional_tools current-kept update (the validated removal notice is
    compiled out before placement, so the history is representable in every
    placement mode).  The completed call is HMAC-owned in PostgreSQL, the
    request reaches the real adapter over a mocked HTTP transport, the wire
    request carries the exact historical identity/call-output linkage plus
    current-only declarations, and a valid 200 response settles actual usage
    exactly once.  The resolver mocks ONLY route selection: the existing
    capability gate runs on the probe, and route capabilities match the
    selected adapter (original local / vLLM / upstream-LLM), not a forced
    codec.
    """
    session = async_test_session
    settings = _group_b_settings()
    spec = _SUCCESS_KINDS[kind]
    key, route = await _seed_owned_history_world(
        session,
        settings=settings,
        provider=spec.provider,
        allowed_capabilities=_ALL_CODEX_CAPS,
        historical_other_route=historical_other_route,
    )
    auth_key = _auth_key(key)
    _assert_key_route_consistency(auth_key, spec.provider)

    if spec.adapter == "local":
        probe = _local_coding_route(route.id, _GROUP_B_UPSTREAM_MODEL)
    elif spec.adapter == "vllm":
        probe = _route_probe(
            route.id,
            spec.provider,
            {**VLLM_CAPS, "responses": _CODEX_RESPONSES_CAPS},
        )
    else:
        probe = _route_probe(
            route.id,
            spec.provider,
            {**upstream_route_capabilities(spec.profile_id), "responses": _CODEX_RESPONSES_CAPS},
        )

    captured: dict = {}
    client = _wire_transport_captured(_SUCCESS_OUTPUT, _SUCCESS_USAGE, captured)
    if spec.adapter == "local":
        adapter = LocalCodingAdapter(
            settings,
            route_capabilities=_LOCAL_CODING_STATIC_CAPS,
            api_key=_GROUP_B_SERVICE_TOKEN,
            http_client=client,
        )
    elif spec.adapter == "vllm":
        adapter = LocalCodingVLLMAdapter(
            settings,
            route_capabilities=VLLM_CAPS,
            api_key=_GROUP_B_SERVICE_TOKEN,
            http_client=client,
        )
    else:
        adapter = ConfiguredUpstreamLLMAdapter(
            settings,
            route_capabilities=upstream_route_capabilities(spec.profile_id),
            api_key=_GROUP_B_SERVICE_TOKEN,
            http_client=client,
        )

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway,
        "_resolve_responses_route",
        _gate_route_resolver(probe),
    )
    monkeypatch.setattr(
        responses_gateway, "get_provider_adapter", lambda route, cfg: adapter
    )

    before = await _group_b_settlement_facts(session, auth_key.gateway_key_id)

    body = base_model()
    body["model"] = "synthetic-codex-model"
    body["store"] = False
    body["input"] = _success_items()
    if interleaved_user:
        body["input"][2]["output"] = "aborted by user"
        body["input"].insert(2, user("synthetic interruption"))
    if output_identity:
        body["input"][2].update(name="read", namespace="functions")
        # Source-derived, client-authored context is not a response to a
        # model call. It may arrive while a real call is pending and must
        # neither satisfy it nor acquire an HMAC reference.
        body["input"].insert(2, {
            "type": "function_call_output", "call_id": None, "id": None,
            "name": "runtime_context", "namespace": "agent",
            "output": "synthetic client context between call and result",
        })
    if kind == "configured-preserve-order":
        # Codex's retained-summary/late-instruction shape after local compaction.
        body["input"] = [
            user("retained synthetic summary"),
            {"role": "developer", "content": [{"type": "input_text", "text": "late instruction"}]},
            *body["input"],
        ]

    response = await handle_response_create(
        payload=ResponsesCreateRequest.model_validate(body),
        authenticated_key=auth_key,
        settings=settings,
    )

    assert response.status_code == 200
    content = json.loads(response.body)
    assert content["output"] == _SUCCESS_OUTPUT

    # Wire request: exact historical identity/call-output linkage and
    # current-only declarations.
    wire = captured["request_json"]
    input_items = wire.get("input")
    assert isinstance(input_items, list)
    if kind == "configured-preserve-order":
        assert input_items[0]["role"] == "user"
        assert input_items[1]["role"] == "developer"
    hist_calls = [
        item
        for item in input_items
        if isinstance(item, dict)
        and item.get("type") == "function_call"
        and item.get("call_id") == "call-1"
    ]
    assert len(hist_calls) == 1
    assert hist_calls[0]["name"] == spec.removed_name
    if spec.namespace is not None:
        # Preserve transports materialize the validated namespace on the
        # provider copy for namespace-less historical calls.
        assert hist_calls[0].get("namespace") == spec.namespace
    else:
        # Codec transports carry the identity in the wire name itself.
        assert hist_calls[0].get("namespace") is None
    hist_outputs = [
        item
        for item in input_items
        if isinstance(item, dict)
        and item.get("type") == "function_call_output"
        and item.get("call_id") == "call-1"
    ]
    assert len(hist_outputs) == 1
    if interleaved_user:
        call_index = input_items.index(hist_calls[0])
        result_index = input_items.index(hist_outputs[0])
        assert result_index == call_index + 2
        assert input_items[call_index + 1] == user("synthetic interruption")
        assert hist_outputs[0]["output"] == "aborted by user"
    if output_identity:
        assert hist_outputs[0]["name"] == spec.removed_name
        if spec.namespace is None:
            assert "namespace" not in hist_outputs[0]
        else:
            assert hist_outputs[0]["namespace"] == spec.namespace
        context_messages = [
            i for i in input_items
            if i.get("role") == "user"
            and any(
                p.get("text") == "synthetic client context between call and result"
                for p in i.get("content", []) if isinstance(p, dict)
            )
        ]
        assert len(context_messages) == 1
        assert context_messages[0]["content"][0]["text"] == (
            'Codex client context {"name":"runtime_context","namespace":"agent"}'
        )
        assert not any(
            i.get("type") == "function_call_output" and i.get("call_id") is None
            for i in input_items
        )
    tool_names = _collect_tool_names(wire.get("tools"))
    assert spec.kept_name in tool_names
    # The removal notice plus the second additional_tools update leave the
    # current declarations without the removed tool.
    assert spec.removed_name not in tool_names

    # Actual usage settled exactly once.
    after = await _group_b_settlement_facts(session, auth_key.gateway_key_id)
    expected_cost = (
        Decimal(5) * _GROUP_B_INPUT_PRICE + Decimal(2) * _GROUP_B_OUTPUT_PRICE
    ) / Decimal(1_000_000)
    assert after[0][0] == before[0][0] + 1
    assert after[0][1] == before[0][1] + 5
    assert after[0][2] == before[0][2] + 2
    assert after[0][3] == before[0][3] + 7
    assert after[0][5] == before[0][5] + expected_cost
    assert after[1][0] == before[1][0] + 7
    assert after[1][1] == before[1][1] + 1
    assert after[1][2] == before[1][2] + expected_cost
    assert after[2] == before[2] + 1
    assert after[3][-1].status == "finalized"
    # The plain message response adds no new replay references.
    assert after[4] == before[4]
    await client.aclose()


@pytest.mark.parametrize(
    ("grant_source", "missing_capability"),
    [
        ("key", "codex_request_envelope"),
        ("key", "codex_client_tools"),
        ("route", "codex_request_envelope"),
        ("route", "codex_client_tools"),
    ],
)
@pytest.mark.parametrize("client_context", [False, True])
@pytest.mark.asyncio
async def test_group_b_missing_codex_grant_denied_before_quota_and_provider(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    grant_source: str,
    missing_capability: str,
    client_context: bool,
) -> None:
    """The selected rev-16 shape fails closed when a Codex grant is missing.

    A missing KEY-side grant is refused by the request policy before route
    resolution; a missing ROUTE-side grant is refused by the existing
    ``enforce_responses_route_capabilities`` gate inside the (route-selection
    only) resolver.  Both denials precede quota reservation, provider
    selection, and any ledger or reservation write.  The world is otherwise
    valid: the historical identity is HMAC-owned on a different provider/model route.
    """
    session = async_test_session
    settings = _group_b_settings()
    provider = "local-coding"

    if grant_source == "key":
        allowed_capabilities = tuple(
            capability for capability in _ALL_CODEX_CAPS if capability != missing_capability
        )
        responses_caps = dict(_CODEX_RESPONSES_CAPS)
        expected_code = "responses_codex_client_tools_not_allowed"
    else:
        allowed_capabilities = _ALL_CODEX_CAPS
        responses_caps = dict(_CODEX_RESPONSES_CAPS)
        del responses_caps[missing_capability]
        expected_code = "responses_route_capability_not_supported"

    key, _route = await _seed_owned_history_world(
        session,
        settings=settings,
        provider=provider,
        allowed_capabilities=allowed_capabilities,
        historical_other_route=True,
    )
    auth_key = _auth_key(key)
    _assert_key_route_consistency(auth_key, provider)

    probe = SimpleNamespace(
        provider=provider,
        supports_streaming=True,
        capabilities={
            "responses": responses_caps,
            **_LOCAL_CODING_STATIC_CAPS,
        },
    )

    body = base_model()
    body["model"] = _GATE_PUBLIC_MODEL
    body["store"] = False
    body["input"] = _success_items()
    if client_context:
        body["input"] = [{
            "type": "function_call_output", "name": "runtime_context",
            "namespace": "agent", "output": "synthetic standalone context",
        }]

    timeline: list[str] = []
    before_reservations = await session.scalar(
        select(func.count()).select_from(QuotaReservation)
    )
    before_ledger = await session.scalar(select(func.count()).select_from(UsageLedger))

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway,
        "_resolve_responses_route",
        _gate_route_resolver(probe),
    )
    for name in ("_reserve_redis_rate_limit", "_reserve_responses_quota"):
        monkeypatch.setattr(
            responses_gateway, name, _deny_before_ownership_sentinel(timeline, name)
        )
    monkeypatch.setattr(
        responses_gateway,
        "get_provider_adapter",
        _deny_before_ownership_sentinel(timeline, "provider"),
    )

    with pytest.raises(OpenAICompatibleError) as exc_info:
        await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body),
            authenticated_key=auth_key,
            settings=settings,
        )

    error = exc_info.value
    assert error.status_code == 400
    assert error.code == expected_code
    # Denial precedes quota reservation and the provider hook.
    assert timeline == []
    after_reservations = await session.scalar(
        select(func.count()).select_from(QuotaReservation)
    )
    after_ledger = await session.scalar(select(func.count()).select_from(UsageLedger))
    assert after_reservations == before_reservations
    assert after_ledger == before_ledger


@pytest.mark.asyncio
async def test_profile_migration_15_to_16_preserves_key_replay_and_usage(
    async_test_session: AsyncSession,
    rev16_client_module: object,
) -> None:
    settings = _replay_settings()
    session = async_test_session
    now = datetime.now(UTC)

    owner, cohort, key = await _seed_key(
        session,
        pin=_pin(_REV15_VERSION, _REV15_DIGEST),
        allowed_providers=("synthetic-native",),
    )
    ledger = await _seed_ledger(session, key=key, owner=owner, cohort=cohort, now=now)
    route = await ModelRoutesRepository(session).create_model_route(
        requested_model=f"codex-226b-{uuid.uuid4().hex}",
        provider="synthetic-native",
        upstream_model="synthetic-upstream",
        endpoint="/v1/responses",
    )
    candidates = _seed_candidates(key.public_key_id[-12:])
    persisted = await _seed_replay_refs(
        session,
        settings=settings,
        key=key,
        ledger=ledger,
        candidates=candidates,
        route=route,
        now=now,
    )
    assert persisted == len(candidates)

    before_columns = await _key_column_snapshot(session, key.id)
    assert await _stored_pin(session, key.id) == _pin(_REV15_VERSION, _REV15_DIGEST)
    before_ledger = await _ledger_facts(session, key.id)
    before_refs = await _ref_fingerprints(session, key.id)
    before_audit = await _audit_count(session, key.id)
    assert before_audit == 0
    assert len(before_refs) == len(candidates)
    assert before_ledger[0] == 1
    assert before_ledger[1] == 1_200 and before_ledger[2] == 300

    keys_repo = GatewayKeysRepository(session)
    audit_repo = AuditRepository(session)
    reason = "OAP 226-b qualification: codex profile rev15 to rev16 upgrade"

    def _migrate(apply: bool):
        return migrate_codex_0162_key_profile(
            session=session,
            keys_repository=keys_repo,
            audit_repository=audit_repo,
            gateway_key_id=key.id,
            from_version=_REV15_VERSION,
            from_digest=_REV15_DIGEST,
            target="active",
            action="upgrade",
            actor_admin_id=None,
            reason=reason,
            apply=apply,
        )

    # Negative: a drifted source digest on the same revision must fail
    # closed before any row write.
    with pytest.raises(CodexModuleUpgradeError) as drifted:
        await migrate_codex_0162_key_profile(
            session=session,
            keys_repository=keys_repo,
            audit_repository=audit_repo,
            gateway_key_id=key.id,
            from_version=_REV15_VERSION,
            from_digest="e" * 64,
            target="active",
            action="upgrade",
            actor_admin_id=None,
            reason=reason,
            apply=True,
        )
    assert drifted.value.error_code == "codex_module_upgrade_identity_mismatch"
    assert await _stored_pin(session, key.id) == _pin(_REV15_VERSION, _REV15_DIGEST)
    assert await _key_column_snapshot(session, key.id) == before_columns
    assert await _ref_fingerprints(session, key.id) == before_refs

    # Dry run: no write, no audit.
    dry = await _migrate(apply=False)
    assert dry.status == "dry_run"
    assert dry.changed is False
    assert dry.target_module["version"] == _REV16_VERSION
    assert dry.target_module["fixture_sha256"] == _REV16_DIGEST
    assert await _stored_pin(session, key.id) == _pin(_REV15_VERSION, _REV15_DIGEST)
    assert await _key_column_snapshot(session, key.id) == before_columns
    assert await _ledger_facts(session, key.id) == before_ledger
    assert await _ref_fingerprints(session, key.id) == before_refs
    assert await _audit_count(session, key.id) == 0

    # Apply: only the client_module pin moves; every other material field,
    # the full metadata, usage, and replay rows are preserved.
    applied = await _migrate(apply=True)
    assert applied.status == "applied"
    assert applied.changed is True
    assert await _stored_pin(session, key.id) == _pin(_REV16_VERSION, _REV16_DIGEST)
    assert await _key_column_snapshot(session, key.id) == before_columns
    assert await _ledger_facts(session, key.id) == before_ledger
    assert await _ref_fingerprints(session, key.id) == before_refs
    assert await _audit_count(session, key.id) == 1
    audit_row = (
        (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.entity_id == key.id)
                .order_by(AuditLog.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    assert audit_row is not None
    assert audit_row.action == "upgrade"
    assert audit_row.old_values["client_module"]["fixture_sha256"] == _REV15_DIGEST
    assert audit_row.new_values["client_module"]["fixture_sha256"] == _REV16_DIGEST

    # Existing same-key HMAC references survive and still verify, including
    # route/provider compatibility against the stored route facts.
    service = CodexReplayService(
        repository=CodexReplayReferencesRepository(session),
        settings=settings,
    )
    authorization = await service.verify_owned_replay(
        candidates=candidates,
        gateway_key_id=key.id,
        now=datetime.now(UTC),
    )
    assert len(authorization.references) == len(candidates)
    service.verify_route_compatibility(
        authorization,
        provider=route.provider,
        route_id=route.id,
        upstream_model=route.upstream_model,
    )

    # Idempotency: repeating the exact target is a no-op without audit.
    repeat = await _migrate(apply=True)
    assert repeat.status == "already_at_target"
    assert repeat.changed is False
    assert await _audit_count(session, key.id) == 1
    assert await _stored_pin(session, key.id) == _pin(_REV16_VERSION, _REV16_DIGEST)
    assert await _key_column_snapshot(session, key.id) == before_columns
    assert await _ledger_facts(session, key.id) == before_ledger
    assert await _ref_fingerprints(session, key.id) == before_refs

@pytest.mark.asyncio
async def test_preserve_wire_bodies_distinct_for_distinct_validated_namespaces(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two namespace-less histories with distinct validated namespaces differ.

    Regression for the preserve identity loss: a client item that omits the
    namespace must be materialized on the provider copy from the VALIDATED
    binding, so two histories bound to different namespaces can no longer
    produce identical preserve wire bodies.
    """
    session = async_test_session
    settings = _group_b_settings()
    provider = "synthetic-llama"
    capabilities = {
        **upstream_route_capabilities("llama-cpp-qwen-v1"),
        "responses": _CODEX_RESPONSES_CAPS,
    }

    captured_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"id": "resp-226b", "output": _SUCCESS_OUTPUT, "usage": _SUCCESS_USAGE},
            headers={"content-type": "application/json"},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = ConfiguredUpstreamLLMAdapter(
        settings,
        route_capabilities=upstream_route_capabilities("llama-cpp-qwen-v1"),
        api_key=_GROUP_B_SERVICE_TOKEN,
        http_client=client,
    )

    async def _db_session(request: object | None = None):
        yield session

    monkeypatch.setattr(
        responses_gateway, "_get_db_session_after_auth_header_check", _db_session
    )
    monkeypatch.setattr(
        responses_gateway, "get_provider_adapter", lambda route, cfg: adapter
    )

    for namespace in ("functions", "clock"):
        now = datetime.now(UTC)
        owner, cohort, key = await _seed_key(
            session,
            pin=_pin(_REV16_VERSION, _REV16_DIGEST),
            allowed_providers=(provider,),
        )
        ledger = await _seed_ledger(session, key=key, owner=owner, cohort=cohort, now=now)
        route = await ModelRoutesRepository(session).create_model_route(
            requested_model=f"codex-226b-{uuid.uuid4().hex}",
            provider=provider,
            upstream_model="synthetic-upstream",
            endpoint="/v1/responses",
        )
        await PricingRulesRepository(session).create_pricing_rule(
            provider=provider,
            upstream_model="synthetic-upstream",
            valid_from=now - timedelta(minutes=1),
            endpoint="/v1/responses",
            currency="EUR",
            input_price_per_1m=_GROUP_B_INPUT_PRICE,
            output_price_per_1m=_GROUP_B_OUTPUT_PRICE,
        )
        candidate = (
            CodexReplayRequestCandidate(
                item_kind="function_call",
                item_id="fc-1",
                call_id="call-1",
                tool_namespace=namespace,
                tool_name="read",
            ),
        )
        persisted = await _seed_replay_refs(
            session, settings=settings, key=key, ledger=ledger, candidates=candidate, route=route, now=now
        )
        assert persisted == 1

        monkeypatch.setattr(
            responses_gateway,
            "_resolve_responses_route",
            _gate_route_resolver(_route_probe(route.id, provider, capabilities)),
        )

        body = base_model()
        body["model"] = "synthetic-codex-model"
        body["store"] = False
        body["input"] = [
            decl(ns(namespace, fn("read")), item_id="d1"),
            call("read", "call-1", id_="fc-1"),  # namespace omitted by the client
            out("call-1"),
            user("bounded"),
        ]

        response = await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body),
            authenticated_key=_auth_key(key),
            settings=settings,
        )
        assert response.status_code == 200

    assert len(captured_bodies) == 2

    def _hist_call(wire_body: dict) -> dict:
        matches = [
            item
            for item in wire_body["input"]
            if isinstance(item, dict)
            and item.get("type") == "function_call"
            and item.get("call_id") == "call-1"
        ]
        assert len(matches) == 1
        return matches[0]

    assert _hist_call(captured_bodies[0])["namespace"] == "functions"
    assert _hist_call(captured_bodies[1])["namespace"] == "clock"
    # Distinct validated identities must give distinct preserve wire bodies.
    assert captured_bodies[0] != captured_bodies[1]
    await client.aclose()


@pytest.mark.parametrize("denial", ["model", "provider"])
@pytest.mark.asyncio
async def test_cross_route_tool_history_cannot_bypass_destination_key_permissions(
    async_test_session: AsyncSession,
    rev16_client_module: object,
    monkeypatch: pytest.MonkeyPatch,
    denial: str,
) -> None:
    from dataclasses import replace

    from slaif_gateway.db.repositories.provider_configs import ProviderConfigsRepository

    session = async_test_session
    settings = _group_b_settings()
    key, route = await _seed_owned_history_world(
        session, settings=settings, provider="local-coding",
        allowed_capabilities=_ALL_CODEX_CAPS, historical_other_route=True,
    )
    route.capabilities = {**_LOCAL_CODING_STATIC_CAPS, "responses": dict(_CODEX_RESPONSES_CAPS)}
    await ProviderConfigsRepository(session).create_provider_config(
        provider=route.provider, display_name="Synthetic destination",
        base_url="http://127.0.0.1:18031/v1", api_key_env_var="SYNTHETIC_SERVICE_TOKEN",
    )
    await session.flush()
    auth_key = _auth_key(key)
    auth_key = replace(
        auth_key,
        allowed_models=("some-other-model",) if denial == "model" else auth_key.allowed_models,
        allowed_providers=("historical-provider",) if denial == "provider" else auth_key.allowed_providers,
    )
    timeline = []
    original_verify = responses_gateway._verify_owned_codex_replay_references

    async def verify(**kwargs):
        result = await original_verify(**kwargs)
        timeline.append("ownership")
        return result

    async def db_session(request=None):
        yield session

    monkeypatch.setattr(responses_gateway, "_get_db_session_after_auth_header_check", db_session)
    monkeypatch.setattr(responses_gateway, "_verify_owned_codex_replay_references", verify)
    for name in ("_reserve_redis_rate_limit", "_reserve_responses_quota", "get_provider_adapter"):
        monkeypatch.setattr(responses_gateway, name, _deny_before_ownership_sentinel(timeline, name))
    body = _group_b_body()
    body["input"] = _success_items()
    before = await _group_b_settlement_facts(session, key.id)
    with pytest.raises(OpenAICompatibleError) as exc:
        await handle_response_create(
            payload=ResponsesCreateRequest.model_validate(body),
            authenticated_key=auth_key, settings=settings,
        )
    assert exc.value.status_code == 403
    assert exc.value.code == f"{denial}_not_allowed_for_key"
    assert timeline == ["ownership"]
    assert await _group_b_settlement_facts(session, key.id) == before
