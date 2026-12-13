"""Orchestration for OpenAI-compatible chat completions."""

from __future__ import annotations

import asyncio
import copy
import time
import uuid
from datetime import UTC, datetime
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

import anyio
import structlog
from fastapi.responses import JSONResponse
from starlette.requests import Request
from starlette.responses import StreamingResponse

from slaif_gateway.cache.redis import get_redis_client_from_app
from slaif_gateway.api import dependencies as dependencies_module
from slaif_gateway.api.accounting_errors import openai_error_from_accounting_error
from slaif_gateway.api.auth_errors import openai_error_from_auth_error
from slaif_gateway.api.endpoint_policy_errors import (
    openai_error_from_endpoint_policy_error,
)
from slaif_gateway.api.errors import OpenAICompatibleError
from slaif_gateway.api.policy_errors import openai_error_from_request_policy_error
from slaif_gateway.api.pricing_errors import openai_error_from_pricing_error
from slaif_gateway.api.provider_errors import openai_error_from_provider_error
from slaif_gateway.api.quota_errors import openai_error_from_quota_error
from slaif_gateway.api.rate_limit_errors import openai_error_from_rate_limit_error
from slaif_gateway.api.routing_errors import openai_error_from_route_resolution_error
from slaif_gateway.config import Settings
from slaif_gateway.services.chat_completion_extensions import parse_chat_completion_extensions
from slaif_gateway.db.repositories.fx_rates import FxRatesRepository
from slaif_gateway.db.repositories.owners import OwnersRepository
from slaif_gateway.db.repositories.keys import GatewayKeysRepository
from slaif_gateway.db.repositories.pricing import PricingRulesRepository
from slaif_gateway.db.repositories.provider_configs import ProviderConfigsRepository
from slaif_gateway.db.repositories.quota import QuotaReservationsRepository
from slaif_gateway.db.repositories.routing import ModelRoutesRepository
from slaif_gateway.db.repositories.usage import UsageLedgerRepository
from slaif_gateway.db.repositories.usage_profiles import UsageProfilesRepository
from slaif_gateway.providers.errors import ProviderError
from slaif_gateway.providers.errors import ProviderHTTPError
from slaif_gateway.providers.factory import get_provider_adapter
from slaif_gateway.modules.clients.registry import normalize_default_client_request
from slaif_gateway.modules.clients.agent_chat import (
    AgentChatModuleSelectionError,
    AgentChatRequestError,
    resolve_chat_client_module,
)
from slaif_gateway.modules.servers.registry import (
    ensure_client_server_pair,
    resolve_server_module,
)
from slaif_gateway.providers.errors import ProviderConfigurationError
from slaif_gateway.metrics import (
    add_cost_eur,
    add_tokens,
    increment_accounting_failure,
    increment_provider_diagnostic_generated,
    increment_provider_http_error,
    increment_quota_rejection,
    increment_rate_limit_heartbeat_failure,
    increment_rate_limit_rejection,
    increment_rate_limit_release_failure,
    observe_provider_call,
    record_provider_call_result,
)
from slaif_gateway.schemas.auth import AuthenticatedGatewayKey
from slaif_gateway.schemas.accounting import FinalizedAccountingResult
from slaif_gateway.schemas.openai import ChatCompletionRequest
from slaif_gateway.schemas.policy import ChatCompletionPolicyResult
from slaif_gateway.schemas.pricing import ChatCostEstimate
from slaif_gateway.schemas.providers import ProviderRequest, ProviderResponse, ProviderStreamChunk
from slaif_gateway.schemas.quota import QuotaReservationResult
from slaif_gateway.schemas.rate_limits import (
    LazyThrottlingPolicy,
    RateLimitPolicy,
    RateLimitResult,
)
from slaif_gateway.schemas.routing import RouteResolutionResult
from slaif_gateway.services.accounting import AccountingService
from slaif_gateway.services.accounting_errors import AccountingError
from slaif_gateway.services.chat_completion_route_capabilities import (
    enforce_chat_completion_route_capabilities,
    is_fixed_request_module_billing,
)
from slaif_gateway.services.chat_streaming_live_burn import (
    CHAT_STREAMING_LIVE_BURN_ERROR_CODE,
    CHAT_STREAMING_LIVE_BURN_ERROR_MESSAGE,
    ChatStreamingLiveBurnBudget,
    ChatStreamingLiveBurnEstimate,
    ChatStreamingLiveBurnMonitor,
    ChatStreamingLiveBurnPolicy,
    ChatStreamingLiveBurnPolicyError,
    build_chat_streaming_estimate_monitor,
    build_chat_streaming_live_burn_budget,
    chat_streaming_live_burn_policy_from_metadata,
    default_chat_streaming_live_burn_policy,
    pre_provider_chat_streaming_live_burn_error,
    safe_chat_streaming_interrupted_estimate_metadata,
)
from slaif_gateway.services.policy_errors import RequestPolicyError
from slaif_gateway.services.pricing import PricingService
from slaif_gateway.services.pricing_errors import PricingError
from slaif_gateway.services.quota_errors import KeyNotReservableError, QuotaError
from slaif_gateway.services.quota_service import QuotaService
from slaif_gateway.services.auth_service import GatewayAuthError, GatewayAuthService
from slaif_gateway.services.endpoint_policy import (
    CHAT_COMPLETIONS as CHAT_COMPLETIONS_ENDPOINT_ID,
    EndpointPolicyService,
)
from slaif_gateway.services.endpoint_policy_errors import EndpointPolicyError
from slaif_gateway.services.lazy_throttling import (
    LazyAdmissionContext,
    LazyThrottlingAdmission,
    make_request_disconnect_probe,
    policy_changed_while_waiting_error,
    wait_for_rate_limit_admission
)
from slaif_gateway.services.rate_limit_errors import (
    ConcurrencyRateLimitExceededError,
    RateLimitError,
    RedisRateLimitUnavailableError,
    RequestRateLimitExceededError,
    TokenRateLimitExceededError,
)
from slaif_gateway.services.rate_limit_policy import (
    build_rate_limit_policy,
    effective_lazy_throttling_policy,
)
from slaif_gateway.services.rate_limit_service import RedisRateLimitService
from slaif_gateway.services.openai_compatible_request_boundary import (
    OpenAICompatibleRequestBoundaryError,
    enforce_openai_compatible_request_boundary,
)
from slaif_gateway.services.media_input_estimation import apply_media_input_estimate
from slaif_gateway.services.request_policy import ChatCompletionRequestPolicy
from slaif_gateway.services.route_resolution import RouteResolutionService
from slaif_gateway.services.routing_errors import RouteResolutionError
from slaif_gateway.services.upstream_request_contracts import normalize_chat_completion_upstream_request
from slaif_gateway.services.upstream_payloads import build_chat_completion_upstream_body
from slaif_gateway.services.usage_profile_service import (
    UsageProfileService,
    build_chat_completion_tool_metadata,
)
from slaif_gateway.providers.streaming import format_openai_error_event

get_db_session_after_auth_header_check = dependencies_module.get_db_session_after_auth_header_check
_get_db_session_after_auth_header_check = get_db_session_after_auth_header_check
logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class _RateLimitReservation:
    service: RedisRateLimitService
    policy: RateLimitPolicy
    gateway_key_id: uuid.UUID
    request_id: str
    concurrency_reserved: bool
    # Populated only when the request genuinely waited: the revalidated
    # (current) admission context that superseded the pre-wait context (R4).
    refreshed_context: LazyAdmissionContext | None = None


@dataclass(frozen=True, slots=True)
class _ChatCompletionQuotaReservation:
    cost_estimate: ChatCostEstimate
    reservation: QuotaReservationResult
    live_burn_budget: ChatStreamingLiveBurnBudget | None


def _build_safe_chat_completion_upstream_body(
    *,
    policy_result: ChatCompletionPolicyResult,
    upstream_model: str,
    configured_extensions: frozenset[str] = frozenset(),
) -> dict[str, object]:
    try:
        # Core fields retain the strict normalized reconstruction contract.
        # Only already-validated operator extensions are added separately.
        core_body = {
            name: value for name, value in policy_result.effective_body.items()
            if name not in configured_extensions
        }
        normalized_request = normalize_chat_completion_upstream_request(
            core_body,
            requested_model=policy_result.effective_body["model"],
            upstream_model=upstream_model,
        )
        outbound = build_chat_completion_upstream_body(normalized_request)
        outbound.update({
            name: copy.deepcopy(policy_result.effective_body[name])
            for name in configured_extensions if name in policy_result.effective_body
        })
        return outbound
    except (TypeError, ValueError) as exc:
        raise OpenAICompatibleError(
            "Request contains fields that are not approved for upstream forwarding.",
            status_code=400,
            error_type="invalid_request_error",
            code="upstream_payload_not_approved",
        ) from exc


def _resolve_chat_client_module(authenticated_key: AuthenticatedGatewayKey):
    """Select a Chat profile ONLY from authenticated server-side metadata.

    ``None`` (absent pin) keeps the existing default Chat behavior. A
    present pin is resolved strictly against the finite static registry;
    any unknown/stale/malformed pin fails closed before admission.
    """
    pin = getattr(authenticated_key, "chat_client_module", None)
    if pin is None:
        return None
    return resolve_chat_client_module(pin)


def _openai_error_from_chat_module_selection_error(
    exc: AgentChatModuleSelectionError,
) -> OpenAICompatibleError:
    return OpenAICompatibleError(
        "The selected Chat client module is unavailable for this request.",
        status_code=400,
        error_type="invalid_request_error",
        code=exc.error_code,
    )


def _openai_error_from_chat_request_error(exc: AgentChatRequestError) -> OpenAICompatibleError:
    return OpenAICompatibleError(
        "The request is not valid for the selected Chat client profile.",
        status_code=400,
        error_type="invalid_request_error",
        code=exc.error_code,
        param=exc.param,
    )


def _observe_chat_capture_module_provenance(request, chat_module) -> None:
    """Record the selected Chat module identity for the capture sidecar.

    Observation-only: bounded, content-free, best-effort, and never
    affects routing, admission, or accounting.  A no-op when no request
    scope is bound, the capture channel is unavailable, or the default
    dialect (no selected profile) is in force.
    """
    if request is None or chat_module is None:
        return
    try:
        from slaif_gateway.services.request_capture import (
            record_scope_capture_provenance,
        )

        record_scope_capture_provenance(
            request.scope,
            module_id=getattr(chat_module, "module_id", None),
            module_version=getattr(chat_module, "module_version", None),
            module_fixture_sha256=getattr(chat_module, "fixture_sha256", None),
        )
    except Exception:  # noqa: BLE001 - observability must never affect the request
        pass


def _chat_module_identity(module) -> tuple[str, str, str] | None:
    """Reviewed profile identity (None for the default dialect)."""
    if module is None:
        return None
    return (module.module_id, module.module_version, module.fixture_sha256)


def _ensure_chat_client_server_pair(
    client_module_id: str, route: RouteResolutionResult
) -> None:
    """Enforce the selected Chat profile's reviewed server pair.

    Runs on the trusted resolved route descriptor BEFORE admission
    (rate-limit/quota reservation) and credential lookup, and again on
    the refreshed route after a real wait. The default Chat dialect is
    never gated here (its existing factory-side pair check is
    unchanged).
    """
    try:
        descriptor = resolve_server_module(
            route.provider,
            getattr(route, "provider_kind", None),
            getattr(route, "capabilities", None),
        )
        ensure_client_server_pair(client_module_id, descriptor.module_id)
    except ProviderConfigurationError as exc:
        raise OpenAICompatibleError(
            "The selected Chat client and server modules are not compatible.",
            status_code=400,
            error_type="invalid_request_error",
            code="incompatible_client_server_pair",
        ) from exc


async def handle_chat_completion(
    *,
    payload: ChatCompletionRequest,
    authenticated_key: AuthenticatedGatewayKey,
    settings: Settings,
    request: Request | None = None,
):
    try:
        chat_module = _resolve_chat_client_module(authenticated_key)
    except AgentChatModuleSelectionError as exc:
        # A stored but unknown/stale/malformed Chat pin fails closed BEFORE
        # validation, admission, or any upstream activity.
        raise _openai_error_from_chat_module_selection_error(exc) from exc
    _observe_chat_capture_module_provenance(request, chat_module)
    try:
        if chat_module is None:
            # Existing default path: historical exclude_none=True behavior.
            raw_payload = payload.model_dump(mode="python", exclude_none=True)
            # A configured extension explicitly supplied as null must reach its
            # value rule rather than disappearing in the historical null dump.
            extension_names = parse_chat_completion_extensions(
                settings.CHAT_COMPLETION_EXTENSIONS_JSON
            ).names
            raw_payload.update({
                name: value for name, value in (payload.model_extra or {}).items()
                if name in extension_names
            })
            body = normalize_default_client_request(
                "/v1/chat/completions", raw_payload
            ).body
        else:
            # Selected profile: presence-preserving dump. An explicitly
            # provided null - including an unknown extra field set to
            # null - must survive to the engine's strict shape and
            # unknown-field checks; exclude_none=True would silently
            # delete it and a prohibited field could be smuggled as null.
            raw_payload = payload.model_dump(mode="python", exclude_unset=True)
            body = chat_module.normalize("/v1/chat/completions", raw_payload).body
    except AgentChatModuleSelectionError as exc:
        raise _openai_error_from_chat_module_selection_error(exc) from exc
    except AgentChatRequestError as exc:
        raise _openai_error_from_chat_request_error(exc) from exc

    if not body.get("model"):
        raise OpenAICompatibleError(
            "The 'model' field is required.",
            status_code=400,
            error_type="invalid_request_error",
            code="missing_model",
            param="model",
        )

    if "messages" not in body:
        raise OpenAICompatibleError(
            "The 'messages' field is required.",
            status_code=400,
            error_type="invalid_request_error",
            code="missing_messages",
            param="messages",
        )

    if not isinstance(body.get("messages"), list):
        raise OpenAICompatibleError(
            "The 'messages' field must be a list.",
            status_code=400,
            error_type="invalid_request_error",
            code="invalid_messages",
            param="messages",
        )

    policy = ChatCompletionRequestPolicy(
        settings=settings,
        chat_client_spec=chat_module.policy_spec if chat_module is not None else None,
    )
    try:
        policy_result = policy.apply(
            body,
            defer_media_limit=True,
            capability_policy_mode=authenticated_key.capability_policy_mode,
        )
    except RequestPolicyError as exc:
        raise openai_error_from_request_policy_error(exc) from exc

    request_id = _request_id_from_request(request)
    route = await _resolve_chat_completion_route(
        authenticated_key=authenticated_key,
        effective_model=policy_result.effective_body["model"],
        policy_result=policy_result,
        request=request,
    )
    if chat_module is not None:
        # Selected profile: the route's server descriptor must carry a
        # reviewed pair for this profile BEFORE any admission or
        # credential lookup (unqualified, native, and signed
        # Responses-only transports fail closed here).
        _ensure_chat_client_server_pair(chat_module.module_id, route)
    try:
        parse_chat_completion_extensions(settings.CHAT_COMPLETION_EXTENSIONS_JSON).enforce_provider(
            policy_result.effective_body, route
        )
        policy_result = apply_media_input_estimate(policy_result, route_capabilities=route.capabilities, input_ceiling=settings.HARD_MAX_INPUT_TOKENS)
    except RequestPolicyError as exc:
        raise openai_error_from_request_policy_error(exc) from exc
    try:
        enforce_openai_compatible_request_boundary(
            policy_result.effective_body,
            route=route,
            endpoint="chat.completions",
        )
    except OpenAICompatibleRequestBoundaryError as exc:
        raise OpenAICompatibleError(
            "Remote image URLs are not enabled for generic OpenAI-compatible providers.",
            status_code=400,
            error_type="invalid_request_error",
            code="openai_compatible_remote_image_not_allowed",
            param=exc.param,
        ) from exc
    upstream_body = _build_safe_chat_completion_upstream_body(
        policy_result=policy_result,
        upstream_model=route.resolved_model,
        configured_extensions=parse_chat_completion_extensions(
            settings.CHAT_COMPLETION_EXTENSIONS_JSON
        ).names,
    )
    rate_limit_reservation = await _reserve_redis_rate_limit(
        authenticated_key=authenticated_key,
        body=body,
        policy_result=policy_result,
        route=route,
        request_id=request_id,
        settings=settings,
        request=request,
    )
    refreshed_context = (
        rate_limit_reservation.refreshed_context if rate_limit_reservation is not None else None
    )
    if refreshed_context is not None:
        # The request genuinely waited: admission was re-validated, so
        # forward under the CURRENT key, request policy result, and route
        # (R4: never forward under a stale pre-wait authorization).
        try:
            refreshed_key = refreshed_context.authenticated_key
            try:
                refreshed_chat_module = _resolve_chat_client_module(refreshed_key)
            except AgentChatModuleSelectionError as exc:
                raise _openai_error_from_chat_module_selection_error(exc) from exc
            if _chat_module_identity(refreshed_chat_module) != _chat_module_identity(chat_module):
                # The Chat profile binding changed while waiting: never
                # forward under a stale pre-wait profile (R4).
                raise policy_changed_while_waiting_error()
            authenticated_key = refreshed_key
            policy_result = refreshed_context.policy_result
            route = refreshed_context.route
            if chat_module is not None:
                # The refreshed route must still carry a reviewed pair
                # for the same profile (R4).
                _ensure_chat_client_server_pair(chat_module.module_id, route)
            upstream_body = _build_safe_chat_completion_upstream_body(
                policy_result=policy_result,
                upstream_model=route.resolved_model,
                configured_extensions=parse_chat_completion_extensions(
                    settings.CHAT_COMPLETION_EXTENSIONS_JSON
                ).names,
            )
        except Exception:
            # Post-acquisition refresh denial: release any acquired
            # concurrency slot exactly once before the error propagates
            # (the success-path release below is never reached on this
            # path).
            await _release_rate_limit_concurrency(rate_limit_reservation, suppress=True)
            raise
    try:
        quota = await _reserve_chat_completion_quota(
            authenticated_key=authenticated_key,
            route=route,
            policy_result=policy_result,
            request_id=request_id,
            request=request,
            settings=settings,
        )
        cost_estimate = quota.cost_estimate
        reservation = quota.reservation

        pre_provider_live_burn = pre_provider_chat_streaming_live_burn_error(
            quota.live_burn_budget
        )
        if policy_result.effective_body.get("stream") is True and pre_provider_live_burn is not None:
            try:
                await _record_streaming_live_burn_abort_estimate(
                    reservation=reservation,
                    authenticated_key=authenticated_key,
                    route=route,
                    cost_estimate=cost_estimate,
                    request_id=request_id,
                    estimate=pre_provider_live_burn,
                    request=request,
                )
            except AccountingError as accounting_exc:
                increment_accounting_failure(accounting_exc.error_code)
                raise openai_error_from_accounting_error(accounting_exc) from accounting_exc
            except QuotaError as quota_exc:
                increment_quota_rejection(quota_exc.error_code)
                raise openai_error_from_quota_error(quota_exc) from quota_exc
            increment_quota_rejection(CHAT_STREAMING_LIVE_BURN_ERROR_CODE)
            raise OpenAICompatibleError(
                CHAT_STREAMING_LIVE_BURN_ERROR_MESSAGE,
                status_code=429,
                error_type="insufficient_quota",
                code=CHAT_STREAMING_LIVE_BURN_ERROR_CODE,
            )

        if policy_result.effective_body.get("stream") is True:
            try:
                response = _streaming_chat_completion_response(
                    authenticated_key=authenticated_key,
                    route=route,
                    policy_result=policy_result,
                    cost_estimate=cost_estimate,
                    reservation=reservation,
                    request_id=request_id,
                    settings=settings,
                    request=request,
                    rate_limit_reservation=rate_limit_reservation,
                    upstream_body=upstream_body,
                    live_burn_budget=quota.live_burn_budget,
                )
                rate_limit_reservation = None
                return response
            except Exception:
                await _release_rate_limit_concurrency(rate_limit_reservation, suppress=True)
                raise

        provider_request = ProviderRequest(
            provider=route.provider,
            upstream_model=route.resolved_model,
            endpoint="chat.completions",
            body=upstream_body,
            request_id=request_id,
        )
        try:
            adapter = get_provider_adapter(route, settings)
            provider_response = await observe_provider_call(
                provider=route.provider,
                endpoint="chat.completions",
                call=lambda: adapter.forward_chat_completion(provider_request),
            )
        except ProviderError as exc:
            try:
                await _record_provider_failure_and_release(
                    reservation=reservation,
                    authenticated_key=authenticated_key,
                    route=route,
                    policy_result=policy_result,
                    cost_estimate=cost_estimate,
                    request_id=request_id,
                    provider_error=exc,
                    request=request,
                )
            except AccountingError as accounting_exc:
                increment_accounting_failure(accounting_exc.error_code)
                raise openai_error_from_accounting_error(accounting_exc) from accounting_exc
            except QuotaError as quota_exc:
                increment_quota_rejection(quota_exc.error_code)
                raise openai_error_from_quota_error(quota_exc) from quota_exc
            raise openai_error_from_provider_error(exc) from exc

        try:
            accounting_result = await _finalize_successful_chat_completion(
                reservation=reservation,
                authenticated_key=authenticated_key,
                route=route,
                policy_result=policy_result,
                cost_estimate=cost_estimate,
                provider_response=provider_response,
                request_id=request_id,
                request=request,
            )
            _record_provider_success_metrics(
                route=route,
                provider_response=provider_response,
                accounting_result=accounting_result,
            )
        except AccountingError as exc:
            increment_accounting_failure(exc.error_code)
            raise openai_error_from_accounting_error(exc) from exc
        except QuotaError as exc:
            increment_quota_rejection(exc.error_code)
            raise openai_error_from_quota_error(exc) from exc

        response = JSONResponse(
            status_code=provider_response.status_code,
            content=dict(provider_response.json_body),
        )
    except Exception:
        await _release_rate_limit_concurrency(rate_limit_reservation, suppress=True)
        raise

    await _release_rate_limit_concurrency(rate_limit_reservation, suppress=False)
    return response


def _streaming_chat_completion_response(
    *,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    policy_result: ChatCompletionPolicyResult,
    cost_estimate: ChatCostEstimate,
    reservation: QuotaReservationResult,
    request_id: str,
    settings: Settings,
    request: Request | None,
    rate_limit_reservation: _RateLimitReservation | None,
    upstream_body: dict[str, object],
    live_burn_budget: ChatStreamingLiveBurnBudget | None,
) -> StreamingResponse:
    adapter = get_provider_adapter(route, settings)
    provider_request = ProviderRequest(
        provider=route.provider,
        upstream_model=route.resolved_model,
        endpoint="chat.completions",
        body=upstream_body,
        request_id=request_id,
    )

    async def _events():
        start = time.perf_counter()
        usage_chunk: ProviderStreamChunk | None = None
        upstream_request_id: str | None = None
        done_event: str | None = None
        completed = False
        provider_status = "error"
        stream_estimate_monitor = build_chat_streaming_estimate_monitor(
            cost_estimate=cost_estimate,
            estimate_multiplier=settings.CHAT_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER,
            budget=live_burn_budget,
        )
        heartbeat_stop = asyncio.Event()
        heartbeat_task = _start_rate_limit_heartbeat(
            rate_limit_reservation,
            stop_event=heartbeat_stop,
        )
        try:
            async for chunk in adapter.stream_chat_completion(provider_request):
                if chunk.upstream_request_id:
                    upstream_request_id = chunk.upstream_request_id
                if chunk.usage is not None:
                    usage_chunk = chunk
                if chunk.is_done:
                    completed = True
                    done_event = chunk.raw_sse_event
                    continue
                live_burn_estimate = stream_estimate_monitor.observe_chunk(chunk.json_body)
                if live_burn_estimate is not None:
                    await _record_streaming_live_burn_abort_estimate(
                        reservation=reservation,
                        authenticated_key=authenticated_key,
                        route=route,
                        cost_estimate=cost_estimate,
                        request_id=request_id,
                        estimate=live_burn_estimate,
                        request=request,
                    )
                    provider_status = "interrupted"
                    yield format_openai_error_event(
                        message=CHAT_STREAMING_LIVE_BURN_ERROR_MESSAGE,
                        error_type="insufficient_quota",
                        code=CHAT_STREAMING_LIVE_BURN_ERROR_CODE,
                        request_id=request_id,
                    )
                    return
                yield chunk.raw_sse_event

            if completed and usage_chunk is not None:
                provider_response = _provider_response_from_stream(
                    route=route,
                    chunk=usage_chunk,
                    upstream_request_id=upstream_request_id,
                )
                provider_completed_record = await _record_provider_completed_before_finalization(
                    reservation=reservation,
                    authenticated_key=authenticated_key,
                    route=route,
                    cost_estimate=cost_estimate,
                    provider_response=provider_response,
                    request_id=request_id,
                    request=request,
                )
                try:
                    accounting_result = await _finalize_successful_chat_completion(
                        reservation=reservation,
                        authenticated_key=authenticated_key,
                        route=route,
                        policy_result=policy_result,
                        cost_estimate=cost_estimate,
                        provider_response=provider_response,
                        request_id=request_id,
                        request=request,
                        streaming=True,
                        provider_completed_usage_ledger_id=(
                            provider_completed_record.usage_ledger_id
                        ),
                    )
                except AccountingError as exc:
                    await _mark_provider_completed_finalization_failed(
                        usage_ledger_id=provider_completed_record.usage_ledger_id,
                        reservation_id=reservation.reservation_id,
                        error=exc,
                        request=request,
                    )
                    raise
                except QuotaError as exc:
                    await _mark_provider_completed_finalization_failed(
                        usage_ledger_id=provider_completed_record.usage_ledger_id,
                        reservation_id=reservation.reservation_id,
                        error=exc,
                        request=request,
                    )
                    raise
                _record_provider_success_metrics(
                    route=route,
                    provider_response=provider_response,
                    accounting_result=accounting_result,
                )
                provider_status = "success"
                if done_event is not None:
                    yield done_event
            else:
                await _finalize_streaming_interruption_after_output(
                    reservation=reservation,
                    authenticated_key=authenticated_key,
                    route=route,
                    policy_result=policy_result,
                    cost_estimate=cost_estimate,
                    request_id=request_id,
                    provider_error=ProviderError(
                        "Provider stream completed without final usage.",
                        provider=route.provider,
                        upstream_status_code=200 if completed else None,
                        error_code="stream_usage_missing",
                    ),
                    request=request,
                    estimate_reason="chat_streaming_usage_missing_estimated",
                    stream_estimate_monitor=stream_estimate_monitor,
                )
                provider_status = "incomplete"
                yield format_openai_error_event(
                    message=(
                        "Provider stream completed without final usage metadata; "
                        "accounting could not finalize successfully."
                    ),
                    error_type="provider_error",
                    code="stream_usage_missing",
                    request_id=request_id,
                )
        except asyncio.CancelledError:
            with anyio.CancelScope(shield=True):
                await _finalize_streaming_interruption_after_output(
                    reservation=reservation,
                    authenticated_key=authenticated_key,
                    route=route,
                    policy_result=policy_result,
                    cost_estimate=cost_estimate,
                    request_id=request_id,
                    provider_error=ProviderError(
                        "Client disconnected during streaming response.",
                        provider=route.provider,
                        error_code="client_disconnected",
                    ),
                    request=request,
                    estimate_reason="chat_streaming_client_disconnected_estimated",
                    stream_estimate_monitor=stream_estimate_monitor,
                )
            raise
        except ProviderError as exc:
            await _finalize_streaming_interruption_after_output(
                reservation=reservation,
                authenticated_key=authenticated_key,
                route=route,
                policy_result=policy_result,
                cost_estimate=cost_estimate,
                request_id=request_id,
                provider_error=exc,
                request=request,
                estimate_reason="chat_streaming_provider_error_estimated",
                stream_estimate_monitor=stream_estimate_monitor,
            )
            yield format_openai_error_event(
                message=exc.safe_message,
                error_type=exc.error_type,
                code=exc.error_code,
            )
        except AccountingError as exc:
            increment_accounting_failure(exc.error_code)
            yield format_openai_error_event(
                message=exc.safe_message,
                error_type=exc.error_type,
                code=exc.error_code,
            )
        except QuotaError as exc:
            increment_quota_rejection(exc.error_code)
            yield format_openai_error_event(
                message=exc.safe_message,
                error_type=exc.error_type,
                code=exc.error_code,
            )
        finally:
            with anyio.CancelScope(shield=True):
                heartbeat_stop.set()
                if heartbeat_task is not None:
                    heartbeat_task.cancel()
                    try:
                        await heartbeat_task
                    except asyncio.CancelledError:
                        pass
                await _release_rate_limit_concurrency(rate_limit_reservation, suppress=True)
                record_provider_call_result(
                    provider=route.provider,
                    endpoint="chat.completions",
                    status=provider_status,
                    duration_seconds=time.perf_counter() - start,
                )

    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


async def _reserve_redis_rate_limit(
    *,
    authenticated_key: AuthenticatedGatewayKey,
    body: Mapping[str, object],
    policy_result: ChatCompletionPolicyResult,
    route: RouteResolutionResult,
    request_id: str,
    settings: Settings,
    request: Request | None,
) -> _RateLimitReservation | None:
    """Reserve temporary Redis rate-limit capacity for one chat request.

    On a temporary limiter denial under an explicitly enabled wait mode the
    bounded wait-for-admission loop runs and the returned reservation carries
    ``refreshed_context``: the REVALIDATED (current) admission context the
    caller must use for forwarding (R4: never forward under a stale pre-wait
    authorization). Without a wait ``refreshed_context`` is None.
    """
    if not settings.ENABLE_REDIS_RATE_LIMITS:
        return None

    policy = build_rate_limit_policy(authenticated_key=authenticated_key, settings=settings)
    if not policy.has_limits():
        return None

    if request is None:
        exc = OpenAICompatibleError(
            "Rate limit service is unavailable.",
            status_code=503,
            error_type="server_error",
            code="redis_rate_limit_unavailable",
        )
        raise exc

    try:
        redis_client = get_redis_client_from_app(request)
    except RuntimeError as exc:
        rate_limit_exc = RedisRateLimitUnavailableError()
        increment_rate_limit_rejection(rate_limit_exc.error_code)
        raise openai_error_from_rate_limit_error(rate_limit_exc) from exc
    fail_closed = settings.rate_limit_fail_closed()
    service = RedisRateLimitService(redis_client, fail_closed=fail_closed)
    estimated_tokens = policy_result.estimated_input_tokens + policy_result.effective_output_tokens
    initial_context = LazyAdmissionContext(
        gateway_key_id=authenticated_key.gateway_key_id,
        authenticated_key=authenticated_key,
        limiter_policy=policy,
        policy_result=policy_result,
        route=route,
        estimated_tokens=estimated_tokens,
    )
    try:
        await service.check_and_reserve(
            gateway_key_id=authenticated_key.gateway_key_id,
            request_id=request_id,
            estimated_tokens=estimated_tokens,
            policy=policy,
        )
    except (
        RequestRateLimitExceededError,
        TokenRateLimitExceededError,
        ConcurrencyRateLimitExceededError,
    ) as exc:
        lazy_policy = effective_lazy_throttling_policy(
            authenticated_key=authenticated_key,
            settings=settings,
        )
        if lazy_policy.is_wait_mode():
            # Temporary denial with an explicitly enabled wait mode: bounded
            # lazy admission (R3). Hard refusals (Redis unavailable, invalid
            # policy) never reach this branch; hard quota/security/fence/
            # pricing refusals are detected non-mutatingly and fail
            # immediately WITHOUT waiting (R5).
            try:
                await _preflight_lazy_wait_hard_quota(
                    authenticated_key=authenticated_key,
                    route=route,
                    policy_result=policy_result,
                    request=request,
                )
                final_context = await _wait_for_lazy_admission(
                    service=service,
                    admission=LazyThrottlingAdmission(redis_client, fail_closed=fail_closed),
                    initial_context=initial_context,
                    lazy_policy=lazy_policy,
                    request_id=request_id,
                    estimated_tokens=estimated_tokens,
                    body=body,
                    request=request,
                    settings=settings,
                )
            except RateLimitError as wait_exc:
                # Deadline / waiting-cap exhaustion (and re-validation limiter
                # errors) keep the honest OpenAI-shaped 429 mapping. Client
                # disconnect cancellation is a BaseException and propagates
                # unchanged so no response is fabricated.
                increment_rate_limit_rejection(wait_exc.error_code)
                raise openai_error_from_rate_limit_error(wait_exc) from wait_exc
            return _build_rate_limit_reservation(
                service=service,
                context=final_context,
                request_id=request_id,
                refreshed_context=final_context,
            )
        increment_rate_limit_rejection(exc.error_code)
        raise openai_error_from_rate_limit_error(exc) from exc
    except RateLimitError as exc:
        # Non-transient limiter errors (Redis unavailable in fail-closed mode,
        # invalid policy, ...) keep their existing immediate 503/400 mapping;
        # they never enter the wait loop.
        increment_rate_limit_rejection(exc.error_code)
        raise openai_error_from_rate_limit_error(exc) from exc

    return _build_rate_limit_reservation(
        service=service,
        context=initial_context,
        request_id=request_id,
    )


def _build_rate_limit_reservation(
    *,
    service: RedisRateLimitService,
    context: LazyAdmissionContext,
    request_id: str,
    refreshed_context: LazyAdmissionContext | None = None,
) -> _RateLimitReservation:
    return _RateLimitReservation(
        service=service,
        policy=context.limiter_policy,
        gateway_key_id=context.gateway_key_id,
        request_id=request_id,
        concurrency_reserved=context.limiter_policy.concurrent_requests is not None,
        refreshed_context=refreshed_context,
    )


async def _preflight_lazy_wait_hard_quota(
    *,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    policy_result: ChatCompletionPolicyResult,
    request: Request,
) -> None:
    """Non-mutating preflight BEFORE a request may wait (R5).

    Hard refusals (quota limits, key lifecycle, external-tool fence, invalid
    pricing/FX) are not temporary waiting candidates. This mirrors the existing
    hard checks that would otherwise run only after admission, using the same
    read-only services and predicates: no reservation, no mutation, no held
    transaction. A hard refusal fails immediately instead of waiting; the
    final existing atomic quota reservation remains authoritative after
    admission.
    """
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc
    try:
        pricing_service = PricingService(
            pricing_rules_repository=PricingRulesRepository(session),
            fx_rates_repository=FxRatesRepository(session),
        )
        try:
            capture = await pricing_service.capture_pricing_and_fx(
                provider=route.provider,
                model=route.resolved_model,
                endpoint="chat.completions",
            )
            cost_estimate = await pricing_service.estimate_chat_completion_cost(
                route=route,
                policy=policy_result,
                endpoint="chat.completions",
                pricing=capture.pricing,
                fx=capture.fx,
            )
        except PricingError as exc:
            raise openai_error_from_pricing_error(exc) from exc

        # Same projection inputs as the existing atomic reservation (no
        # separate financial implementation).
        reserved_cost_eur = cost_estimate.estimated_total_cost_eur
        if is_fixed_request_module_billing(route.provider_kind, "chat.completions"):
            reserved_tokens = 0
        else:
            reserved_tokens = (
                policy_result.estimated_input_tokens + policy_result.effective_output_tokens
            )

        gateway_key = await GatewayKeysRepository(session).get_gateway_key_by_id(
            authenticated_key.gateway_key_id
        )
        if gateway_key is None:
            quota_exc = KeyNotReservableError("Gateway key cannot reserve quota")
            increment_quota_rejection(quota_exc.error_code)
            raise openai_error_from_quota_error(quota_exc) from None
        quota_service = QuotaService(
            gateway_keys_repository=GatewayKeysRepository(session),
            quota_reservations_repository=QuotaReservationsRepository(session),
        )
        try:
            quota_service._validate_key_can_reserve(gateway_key=gateway_key, now=datetime.now(UTC))
            quota_service._validate_external_tool_fence(gateway_key=gateway_key)
            quota_service._validate_limits(
                gateway_key=gateway_key,
                reserved_cost_eur=reserved_cost_eur,
                reserved_tokens=reserved_tokens,
                reserved_requests=1,
            )
        except QuotaError as exc:
            increment_quota_rejection(exc.error_code)
            raise openai_error_from_quota_error(exc) from exc
    finally:
        await session_iterator.aclose()


async def _wait_for_lazy_admission(
    *,
    service: RedisRateLimitService,
    admission: LazyThrottlingAdmission,
    initial_context: LazyAdmissionContext,
    lazy_policy: LazyThrottlingPolicy,
    request_id: str,
    estimated_tokens: int,
    body: Mapping[str, object],
    request: Request,
    settings: Settings,
) -> LazyAdmissionContext:
    """Run the bounded wait-for-admission loop for one denied request.

    The loop re-attempts the existing atomic Redis limiter (never reserving
    quota or touching the provider) until admitted, the deadline is reached,
    the waiting capacity is full, or re-validation (auth/route/policy after a
    real wait) fails. Each retry runs under the revalidated context, so the
    CURRENT key/policy/route governs admission; the original monotonic
    deadline is never reset by a policy update (R4).
    """
    initial_key_id = initial_context.gateway_key_id

    async def _check_and_reserve(
        *,
        gateway_key_id: uuid.UUID,
        request_id: str,
        estimated_tokens: int,
        policy: RateLimitPolicy,
    ) -> RateLimitResult:
        return await service.check_and_reserve(
            gateway_key_id=gateway_key_id,
            request_id=request_id,
            estimated_tokens=estimated_tokens,
            policy=policy,
        )

    async def _release_slot() -> None:
        # Idempotent: safe whether or not a concurrency slot was reserved.
        await service.release_concurrency(
            gateway_key_id=initial_key_id,
            request_id=request_id,
        )

    outcome = await wait_for_rate_limit_admission(
        check_and_reserve=_check_and_reserve,
        admission=admission,
        initial_context=initial_context,
        estimated_tokens=estimated_tokens,
        lazy_policy=lazy_policy,
        request_id=request_id,
        release_admission_slot=_release_slot,
        revalidate=_revalidate_chat_completion_after_wait(
            body=body,
            original=initial_context,
            original_lazy_policy=lazy_policy,
            request=request,
            settings=settings,
        ),
        max_waiting_total=settings.LAZY_THROTTLING_MAX_WAITING_TOTAL,
        lease_ttl_seconds=settings.LAZY_THROTTLING_WAITING_LEASE_TTL_SECONDS,
        is_disconnected=make_request_disconnect_probe(request),
    )
    return outcome.context


def _revalidate_chat_completion_after_wait(
    *,
    body: Mapping[str, object],
    original: LazyAdmissionContext,
    original_lazy_policy: LazyThrottlingPolicy,
    request: Request,
    settings: Settings,
):
    """Rebuild the CURRENT admission context after a real wait (R4).

    Re-authenticates the key (status/expiry/fence via the existing service on
    a short session), re-checks the CURRENT endpoint allow-list, re-applies
    the current request policy (capability mode), re-resolves the current
    route, and re-checks the request boundary. A key whose current policy no
    longer permits waiting, a key newly denied for this endpoint, or a changed
    key identity or route resolution, is conservatively refused instead of
    forwarding under a stale pre-wait authorization. Mutable usage counters
    are never compared as policy.
    """

    async def _revalidate(_current: LazyAdmissionContext) -> LazyAdmissionContext:
        authorization = request.headers.get("authorization")
        session_iterator = _db_session_iterator(request)
        try:
            session = await anext(session_iterator)
        except StopAsyncIteration as exc:
            raise _database_session_unavailable_error() from exc
        try:
            auth_service = GatewayAuthService(
                settings=settings,
                gateway_keys_repository=GatewayKeysRepository(session),
            )
            try:
                new_key = await auth_service.authenticate_authorization_header(
                    authorization
                )
            except GatewayAuthError as exc:
                raise openai_error_from_auth_error(exc) from exc
            # R4 requires the owner to remain active after a real wait; reuse
            # the existing read-only owner lookup in this same short session.
            owner = await OwnersRepository(session).get_owner_by_id(new_key.owner_id)
            if owner is None or not owner.is_active or owner.anonymized_at is not None:
                raise OpenAICompatibleError(
                    "The key owner is no longer active.",
                    status_code=403,
                    error_type="permission_error",
                    code="owner_not_active",
                )
        finally:
            await session_iterator.aclose()

        # Current endpoint allow-list must still permit this endpoint (R4).
        try:
            EndpointPolicyService().ensure_endpoint_allowed(
                new_key,
                CHAT_COMPLETIONS_ENDPOINT_ID,
            )
        except EndpointPolicyError as exc:
            raise openai_error_from_endpoint_policy_error(exc) from exc

        new_lazy_policy = effective_lazy_throttling_policy(
            authenticated_key=new_key,
            settings=settings,
        )
        if new_lazy_policy != original_lazy_policy:
            # Any change to the waiting policy (disabled, longer, or shorter
            # max-wait / waiting cap) refuses rather than continuing under
            # the former policy; in particular a reduced max-wait cannot let
            # the original longer deadline keep running (R4). The original
            # deadline is never reset by a policy update.
            raise policy_changed_while_waiting_error()

        try:
            new_chat_module = _resolve_chat_client_module(new_key)
        except AgentChatModuleSelectionError as exc:
            raise _openai_error_from_chat_module_selection_error(exc) from exc
        try:
            new_policy_result = ChatCompletionRequestPolicy(
                settings=settings,
                chat_client_spec=(
                    new_chat_module.policy_spec if new_chat_module is not None else None
                ),
            ).apply(
                body,
                defer_media_limit=True,
                capability_policy_mode=new_key.capability_policy_mode,
            )
        except RequestPolicyError as exc:
            raise openai_error_from_request_policy_error(exc) from exc

        new_route = await _resolve_chat_completion_route(
            authenticated_key=new_key,
            effective_model=new_policy_result.effective_body["model"],
            policy_result=new_policy_result,
            request=request,
        )
        try:
            parse_chat_completion_extensions(settings.CHAT_COMPLETION_EXTENSIONS_JSON).enforce_provider(
                new_policy_result.effective_body, new_route
            )
            new_policy_result = apply_media_input_estimate(new_policy_result, route_capabilities=new_route.capabilities, input_ceiling=settings.HARD_MAX_INPUT_TOKENS)
        except RequestPolicyError as exc:
            raise openai_error_from_request_policy_error(exc) from exc
        try:
            enforce_openai_compatible_request_boundary(
                new_policy_result.effective_body,
                route=new_route,
                endpoint="chat.completions",
            )
        except OpenAICompatibleRequestBoundaryError as exc:
            raise OpenAICompatibleError(
                "Remote image URLs are not enabled for generic OpenAI-compatible providers.",
                status_code=400,
                error_type="invalid_request_error",
                code="openai_compatible_remote_image_not_allowed",
                param=exc.param,
            ) from exc

        if new_key.gateway_key_id != original.gateway_key_id or (
            new_route.resolved_model,
            new_route.provider,
        ) != (original.route.resolved_model, original.route.provider):
            raise policy_changed_while_waiting_error()

        # The Chat profile binding and its reviewed transport pair must
        # hold for the CURRENT route before any limiter admission under
        # it (R4): a stale/changed binding or an unqualified pair fails
        # the wait instead of being forwarded.
        try:
            original_chat_module = _resolve_chat_client_module(
                original.authenticated_key
            )
            new_chat_module = _resolve_chat_client_module(new_key)
        except AgentChatModuleSelectionError as exc:
            raise _openai_error_from_chat_module_selection_error(exc) from exc
        if (
            _chat_module_identity(new_chat_module)
            != _chat_module_identity(original_chat_module)
        ):
            raise policy_changed_while_waiting_error()
        if new_chat_module is not None:
            _ensure_chat_client_server_pair(new_chat_module.module_id, new_route)

        return LazyAdmissionContext(
            gateway_key_id=new_key.gateway_key_id,
            authenticated_key=new_key,
            limiter_policy=build_rate_limit_policy(authenticated_key=new_key, settings=settings),
            policy_result=new_policy_result,
            route=new_route,
            estimated_tokens=(
                new_policy_result.estimated_input_tokens + new_policy_result.effective_output_tokens
            ),
        )

    return _revalidate

def _start_rate_limit_heartbeat(
    reservation: _RateLimitReservation | None,
    *,
    stop_event: asyncio.Event,
) -> asyncio.Task[None] | None:
    if reservation is None or not reservation.concurrency_reserved:
        return None
    interval = reservation.policy.concurrency_heartbeat_seconds or 30
    return asyncio.create_task(
        _heartbeat_rate_limit_concurrency_loop(
            reservation,
            interval_seconds=interval,
            stop_event=stop_event,
        )
    )


async def _heartbeat_rate_limit_concurrency_loop(
    reservation: _RateLimitReservation,
    *,
    interval_seconds: int,
    stop_event: asyncio.Event,
) -> None:
    while True:
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            return
        except TimeoutError:
            try:
                await reservation.service.heartbeat_concurrency(
                    gateway_key_id=reservation.gateway_key_id,
                    request_id=reservation.request_id,
                    policy=reservation.policy,
                )
            except RateLimitError as exc:
                increment_rate_limit_heartbeat_failure(exc.error_code)


async def _release_rate_limit_concurrency(
    reservation: _RateLimitReservation | None,
    *,
    suppress: bool,
) -> None:
    if reservation is None or not reservation.concurrency_reserved:
        return
    try:
        await reservation.service.release_concurrency(
            gateway_key_id=reservation.gateway_key_id,
            request_id=reservation.request_id,
        )
    except RateLimitError as exc:
        increment_rate_limit_release_failure(exc.error_code)
        if not suppress:
            raise openai_error_from_rate_limit_error(exc) from exc


async def _reserve_chat_completion_quota(
    *,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    policy_result: ChatCompletionPolicyResult,
    request_id: str,
    request: Request | None,
    settings: Settings,
) -> _ChatCompletionQuotaReservation:
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc

    try:
        pricing_service = PricingService(
            pricing_rules_repository=PricingRulesRepository(session),
            fx_rates_repository=FxRatesRepository(session),
        )
        try:
            capture = await pricing_service.capture_pricing_and_fx(
                provider=route.provider,
                model=route.resolved_model,
                endpoint="chat.completions",
            )
            cost_estimate = await pricing_service.estimate_chat_completion_cost(
                route=route,
                policy=policy_result,
                endpoint="chat.completions",
                pricing=capture.pricing,
                fx=capture.fx,
            )
        except PricingError as exc:
            raise openai_error_from_pricing_error(exc) from exc

        gateway_keys_repository = GatewayKeysRepository(session)
        quota_service = QuotaService(
            gateway_keys_repository=gateway_keys_repository,
            quota_reservations_repository=QuotaReservationsRepository(session),
        )
        try:
            reservation = await quota_service.reserve_for_chat_completion(
                authenticated_key=authenticated_key,
                route=route,
                policy=policy_result,
                cost_estimate=cost_estimate,
                request_id=request_id,
            )
        except QuotaError as exc:
            increment_quota_rejection(exc.error_code)
            raise openai_error_from_quota_error(exc) from exc

        gateway_key = None
        try:
            gateway_key = await gateway_keys_repository.get_gateway_key_by_id(
                authenticated_key.gateway_key_id
            )
        except Exception:  # noqa: BLE001
            gateway_key = None
        live_burn_budget = _build_chat_streaming_live_burn_budget(
            authenticated_key=authenticated_key,
            gateway_key=gateway_key,
            reservation=reservation,
            cost_estimate=cost_estimate,
            settings=settings,
        )

        if hasattr(session, "commit"):
            await session.commit()
        return _ChatCompletionQuotaReservation(
            cost_estimate=cost_estimate,
            reservation=reservation,
            live_burn_budget=live_burn_budget,
        )
    finally:
        await session_iterator.aclose()


async def _resolve_chat_completion_route(
    *,
    authenticated_key: AuthenticatedGatewayKey,
    effective_model: str,
    policy_result: ChatCompletionPolicyResult,
    request: Request | None,
) -> RouteResolutionResult:
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc

    try:
        service = RouteResolutionService(
            model_routes_repository=ModelRoutesRepository(session),
            provider_configs_repository=ProviderConfigsRepository(session),
        )
        try:
            route = await service.resolve_model(
                effective_model,
                authenticated_key,
            )
            enforce_chat_completion_route_capabilities(
                policy_result.effective_body,
                route_capabilities=route.capabilities,
                route_supports_streaming=route.supports_streaming
                and not is_fixed_request_module_billing(route.provider_kind, "chat.completions"),
                requested_model=route.requested_model,
                provider_kind=route.provider_kind,
            )
        except RouteResolutionError as exc:
            raise openai_error_from_route_resolution_error(exc) from exc
        except RequestPolicyError as exc:
            raise openai_error_from_request_policy_error(exc) from exc
        return route
    finally:
        await session_iterator.aclose()


async def _record_provider_failure_and_release(
    *,
    reservation: QuotaReservationResult,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    policy_result: ChatCompletionPolicyResult,
    cost_estimate: ChatCostEstimate,
    request_id: str,
    provider_error: ProviderError,
    request: Request | None,
    streaming: bool = False,
) -> None:
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc

    try:
        accounting_service = AccountingService(
            gateway_keys_repository=GatewayKeysRepository(session),
            quota_reservations_repository=QuotaReservationsRepository(session),
            usage_ledger_repository=UsageLedgerRepository(session),
        )
        kwargs = {
            "request_id": request_id,
            "error_type": provider_error.error_code,
            "error_code": provider_error.error_code,
            "status_code": provider_error.upstream_status_code,
        }
        if provider_error.diagnostic is not None:
            kwargs["provider_diagnostic"] = provider_error.diagnostic.to_safe_dict()
        if streaming:
            kwargs["streaming"] = True
        _record_provider_error_metrics(route=route, provider_error=provider_error)
        await accounting_service.record_provider_failure_and_release(
            reservation.reservation_id,
            authenticated_key,
            route,
            policy_result,
            cost_estimate,
            **kwargs,
        )
        if hasattr(session, "commit"):
            await session.commit()
        return
    finally:
        await session_iterator.aclose()


async def _finalize_streaming_interruption_after_output(
    *,
    reservation: QuotaReservationResult,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    policy_result: ChatCompletionPolicyResult,
    cost_estimate: ChatCostEstimate,
    request_id: str,
    provider_error: ProviderError,
    request: Request | None,
    estimate_reason: str,
    stream_estimate_monitor: ChatStreamingLiveBurnMonitor,
) -> None:
    try:
        if stream_estimate_monitor.estimated_output_tokens > 0:
            _record_provider_error_metrics(route=route, provider_error=provider_error)
            await _record_streaming_interrupted_estimate(
                reservation=reservation,
                authenticated_key=authenticated_key,
                route=route,
                cost_estimate=cost_estimate,
                request_id=request_id,
                response_metadata=safe_chat_streaming_interrupted_estimate_metadata(
                    estimated_input_tokens=cost_estimate.estimated_input_tokens,
                    estimated_output_tokens=stream_estimate_monitor.estimated_output_tokens,
                    estimated_total_tokens=stream_estimate_monitor.estimated_request_tokens,
                    estimated_cost_eur=stream_estimate_monitor.estimated_cost_eur,
                    interruption_reason=estimate_reason,
                    final_provider_usage_available=False,
                ),
                estimated_output_tokens=stream_estimate_monitor.estimated_output_tokens,
                estimated_total_tokens=stream_estimate_monitor.estimated_request_tokens,
                estimated_cost_eur=stream_estimate_monitor.estimated_cost_eur,
                endpoint="chat.completions",
                error_type=provider_error.error_code or "stream_interrupted",
                error_message=provider_error.error_code or "stream_interrupted",
                status_code=provider_error.upstream_status_code,
                estimate_reason=estimate_reason,
                request=request,
            )
        else:
            await _record_provider_failure_and_release(
                reservation=reservation,
                authenticated_key=authenticated_key,
                route=route,
                policy_result=policy_result,
                cost_estimate=cost_estimate,
                request_id=request_id,
                provider_error=provider_error,
                request=request,
                streaming=True,
            )
    except AccountingError as accounting_exc:
        increment_accounting_failure(accounting_exc.error_code)
        raise
    except QuotaError as quota_exc:
        increment_quota_rejection(quota_exc.error_code)
        raise


async def _record_streaming_interrupted_estimate(
    *,
    reservation: QuotaReservationResult,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    cost_estimate: ChatCostEstimate,
    request_id: str,
    response_metadata: dict[str, object],
    estimated_output_tokens: int,
    estimated_total_tokens: int,
    estimated_cost_eur: Decimal,
    endpoint: str,
    error_type: str,
    error_message: str,
    status_code: int | None,
    estimate_reason: str,
    request: Request | None,
) -> FinalizedAccountingResult:
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc

    try:
        accounting_service = AccountingService(
            gateway_keys_repository=GatewayKeysRepository(session),
            quota_reservations_repository=QuotaReservationsRepository(session),
            usage_ledger_repository=UsageLedgerRepository(session),
        )
        result = await accounting_service.record_streaming_interrupted_estimate(
            reservation.reservation_id,
            authenticated_key,
            route,
            cost_estimate,
            request_id,
            estimated_input_tokens=cost_estimate.estimated_input_tokens,
            estimated_output_tokens=estimated_output_tokens,
            estimated_total_tokens=estimated_total_tokens,
            estimated_cost_eur=estimated_cost_eur,
            response_metadata=response_metadata,
            endpoint=endpoint,
            estimate_reason=estimate_reason,
            error_type=error_type,
            error_message=error_message,
            status_code=status_code,
        )
        if hasattr(session, "commit"):
            await session.commit()
        return result
    finally:
        await session_iterator.aclose()


async def _record_streaming_live_burn_abort_estimate(
    *,
    reservation: QuotaReservationResult,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    cost_estimate: ChatCostEstimate,
    request_id: str,
    estimate: ChatStreamingLiveBurnEstimate,
    request: Request | None,
) -> FinalizedAccountingResult:
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc

    try:
        accounting_service = AccountingService(
            gateway_keys_repository=GatewayKeysRepository(session),
            quota_reservations_repository=QuotaReservationsRepository(session),
            usage_ledger_repository=UsageLedgerRepository(session),
        )
        result = await accounting_service.record_streaming_live_burn_interrupted_estimate(
            reservation.reservation_id,
            authenticated_key,
            route,
            cost_estimate,
            request_id,
            estimated_input_tokens=cost_estimate.estimated_input_tokens,
            estimated_output_tokens=estimate.estimated_output_tokens,
            estimated_total_tokens=estimate.estimated_request_tokens,
            estimated_cost_eur=estimate.estimated_cost_eur,
            response_metadata=estimate.metadata,
            endpoint="chat.completions",
        )
        if hasattr(session, "commit"):
            await session.commit()
        return result
    finally:
        await session_iterator.aclose()


async def _finalize_successful_chat_completion(
    *,
    reservation: QuotaReservationResult,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    policy_result: ChatCompletionPolicyResult,
    cost_estimate: ChatCostEstimate,
    provider_response: ProviderResponse,
    request_id: str,
    request: Request | None,
    streaming: bool = False,
    provider_completed_usage_ledger_id: uuid.UUID | None = None,
) -> FinalizedAccountingResult:
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc

    try:
        accounting_service = AccountingService(
            gateway_keys_repository=GatewayKeysRepository(session),
            quota_reservations_repository=QuotaReservationsRepository(session),
            usage_ledger_repository=UsageLedgerRepository(session),
        )
        kwargs = {
            "request_id": request_id,
            "endpoint": "chat.completions",
        }
        if streaming:
            kwargs["streaming"] = True
        if provider_completed_usage_ledger_id is not None:
            kwargs["provider_completed_usage_ledger_id"] = provider_completed_usage_ledger_id
        result = await accounting_service.finalize_successful_response(
            reservation.reservation_id,
            authenticated_key,
            route,
            policy_result,
            cost_estimate,
            provider_response,
            **kwargs,
        )
        if hasattr(session, "commit"):
            await session.commit()
        usage_ledger_id = getattr(result, "usage_ledger_id", None)
        if isinstance(usage_ledger_id, uuid.UUID):
            await _record_usage_profile_after_finalization(
                usage_ledger_id=usage_ledger_id,
                route=route,
                policy_result=policy_result,
                authenticated_key=authenticated_key,
                request=request,
            )
        return result
    finally:
        await session_iterator.aclose()


async def _record_usage_profile_after_finalization(
    *,
    usage_ledger_id: uuid.UUID,
    route: RouteResolutionResult,
    policy_result: ChatCompletionPolicyResult,
    authenticated_key: AuthenticatedGatewayKey,
    request: Request | None,
) -> None:
    """Persist advisory usage profile metadata without affecting responses."""
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration:
        logger.warning(
            "usage_profile.record_skipped",
            reason="database_session_unavailable",
            usage_ledger_id=str(usage_ledger_id),
        )
        return
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "usage_profile.record_failed",
            reason="database_session_error",
            usage_ledger_id=str(usage_ledger_id),
            error=exc.__class__.__name__,
        )
        return

    try:
        service = UsageProfileService(
            usage_ledger_repository=UsageLedgerRepository(session),
            usage_profiles_repository=UsageProfilesRepository(session),
        )
        await service.record_from_usage_ledger(
            usage_ledger_id,
            route=route,
            tool_metadata=build_chat_completion_tool_metadata(policy_result.effective_body),
            profile_metadata=_usage_profile_policy_metadata(
                authenticated_key=authenticated_key,
                effective_body=policy_result.effective_body,
            ),
        )
        if hasattr(session, "commit"):
            await session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "usage_profile.record_failed",
            reason="profile_insert_failed",
            usage_ledger_id=str(usage_ledger_id),
            provider=route.provider,
            requested_model=route.requested_model,
            error=exc.__class__.__name__,
        )
    finally:
        await session_iterator.aclose()


def _usage_profile_policy_metadata(
    *,
    authenticated_key: AuthenticatedGatewayKey,
    effective_body: Mapping[str, object],
) -> dict[str, object]:
    metadata: dict[str, object] = {
        "key_purpose": authenticated_key.key_purpose,
        "capability_policy_mode": authenticated_key.capability_policy_mode,
    }
    if authenticated_key.key_purpose == "trusted_calibration":
        from slaif_gateway.services.hosted_tool_policy import (
            summarize_chat_completion_hosted_capabilities,
        )

        metadata.update(
            summarize_chat_completion_hosted_capabilities(
                effective_body,
                requested_model=str(effective_body.get("model") or ""),
            )
        )
    return metadata


async def _record_provider_completed_before_finalization(
    *,
    reservation: QuotaReservationResult,
    authenticated_key: AuthenticatedGatewayKey,
    route: RouteResolutionResult,
    cost_estimate: ChatCostEstimate,
    provider_response: ProviderResponse,
    request_id: str,
    request: Request | None,
):
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc

    try:
        accounting_service = AccountingService(
            gateway_keys_repository=GatewayKeysRepository(session),
            quota_reservations_repository=QuotaReservationsRepository(session),
            usage_ledger_repository=UsageLedgerRepository(session),
        )
        result = await accounting_service.record_provider_completed_before_finalization(
            reservation.reservation_id,
            authenticated_key,
            route,
            cost_estimate,
            provider_response,
            request_id=request_id,
            endpoint="chat.completions",
            streaming=True,
        )
        if hasattr(session, "commit"):
            await session.commit()
        return result
    finally:
        await session_iterator.aclose()


async def _mark_provider_completed_finalization_failed(
    *,
    usage_ledger_id: uuid.UUID,
    reservation_id: uuid.UUID,
    error: Exception,
    request: Request | None,
) -> None:
    session_iterator = _db_session_iterator(request)
    try:
        session = await anext(session_iterator)
    except StopAsyncIteration as exc:
        raise _database_session_unavailable_error() from exc

    try:
        accounting_service = AccountingService(
            gateway_keys_repository=GatewayKeysRepository(session),
            quota_reservations_repository=QuotaReservationsRepository(session),
            usage_ledger_repository=UsageLedgerRepository(session),
        )
        await accounting_service.mark_provider_completed_finalization_failed(
            usage_ledger_id,
            reservation_id,
            error,
        )
        if hasattr(session, "commit"):
            await session.commit()
    finally:
        await session_iterator.aclose()


def _build_chat_streaming_live_burn_budget(
    *,
    authenticated_key: AuthenticatedGatewayKey,
    gateway_key: object | None,
    reservation: QuotaReservationResult,
    cost_estimate: ChatCostEstimate,
    settings: Settings,
) -> ChatStreamingLiveBurnBudget | None:
    policy = _chat_streaming_live_burn_policy_from_key(
        authenticated_key=authenticated_key,
        gateway_key=gateway_key,
        settings=settings,
    )
    cost_limit = getattr(gateway_key, "cost_limit_eur", authenticated_key.cost_limit_eur)
    token_limit = getattr(gateway_key, "token_limit_total", authenticated_key.token_limit_total)
    cost_used = getattr(gateway_key, "cost_used_eur", authenticated_key.cost_used_eur)
    tokens_used = getattr(gateway_key, "tokens_used_total", authenticated_key.tokens_used_total)
    cost_reserved = getattr(
        gateway_key,
        "cost_reserved_eur",
        authenticated_key.cost_reserved_eur + reservation.reserved_cost_eur,
    )
    tokens_reserved = getattr(
        gateway_key,
        "tokens_reserved_total",
        authenticated_key.tokens_reserved_total + reservation.reserved_tokens,
    )
    return build_chat_streaming_live_burn_budget(
        policy=policy,
        cost_limit_eur=cost_limit,
        token_limit_total=token_limit,
        cost_used_eur=cost_used,
        tokens_used_total=tokens_used,
        cost_reserved_eur=cost_reserved,
        tokens_reserved_total=tokens_reserved,
        current_reserved_cost_eur=reservation.reserved_cost_eur,
        current_reserved_tokens=reservation.reserved_tokens,
        cost_estimate=cost_estimate,
        estimate_multiplier=settings.CHAT_STREAMING_LIVE_BURN_ESTIMATE_MULTIPLIER,
    )


def _chat_streaming_live_burn_policy_from_key(
    *,
    authenticated_key: AuthenticatedGatewayKey,
    gateway_key: object | None,
    settings: Settings,
) -> ChatStreamingLiveBurnPolicy:
    metadata = getattr(gateway_key, "metadata_json", None)
    if isinstance(metadata, Mapping):
        try:
            return chat_streaming_live_burn_policy_from_metadata(
                metadata,
                max_abs_cost_margin_eur=(
                    settings.CHAT_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR
                ),
                max_abs_token_margin=settings.CHAT_STREAMING_LIVE_BURN_MAX_ABS_TOKEN_MARGIN,
            )
        except ChatStreamingLiveBurnPolicyError:
            return default_chat_streaming_live_burn_policy()
    policy = authenticated_key.chat_streaming_live_burn_policy
    if isinstance(policy, Mapping):
        try:
            return chat_streaming_live_burn_policy_from_metadata(
                {"chat_streaming_live_burn": dict(policy)},
                max_abs_cost_margin_eur=(
                    settings.CHAT_STREAMING_LIVE_BURN_MAX_ABS_COST_MARGIN_EUR
                ),
                max_abs_token_margin=settings.CHAT_STREAMING_LIVE_BURN_MAX_ABS_TOKEN_MARGIN,
            )
        except ChatStreamingLiveBurnPolicyError:
            return default_chat_streaming_live_burn_policy()
    return default_chat_streaming_live_burn_policy()


def _provider_response_from_stream(
    *,
    route: RouteResolutionResult,
    chunk: ProviderStreamChunk,
    upstream_request_id: str | None,
) -> ProviderResponse:
    return ProviderResponse(
        provider=chunk.provider,
        upstream_model=chunk.upstream_model,
        status_code=200,
        json_body=dict(chunk.json_body or {}),
        upstream_request_id=upstream_request_id or chunk.upstream_request_id,
        usage=chunk.usage,
        raw_cost_native=chunk.raw_cost_native,
        native_currency=chunk.native_currency,
        headers={},
    )


def _db_session_iterator(request: Request | None):
    try:
        if request is None:
            return _get_db_session_after_auth_header_check()
        return _get_db_session_after_auth_header_check(request)
    except TypeError:
        return _get_db_session_after_auth_header_check()


def _database_session_unavailable_error() -> OpenAICompatibleError:
    return OpenAICompatibleError(
        "Database session could not be created.",
        status_code=500,
        error_type="server_error",
        code="database_session_unavailable",
    )


def _request_id_from_request(request: Request | None) -> str:
    request_id = getattr(getattr(request, "state", None), "gateway_request_id", None)
    if isinstance(request_id, str) and request_id:
        return request_id
    return f"gw-{uuid.uuid4()}"


def _record_provider_success_metrics(
    *,
    route: RouteResolutionResult,
    provider_response: ProviderResponse,
    accounting_result: FinalizedAccountingResult,
) -> None:
    usage = provider_response.usage
    if usage is not None:
        add_tokens(
            provider=route.provider,
            model=route.resolved_model,
            token_type="prompt",
            count=usage.prompt_tokens,
        )
        add_tokens(
            provider=route.provider,
            model=route.resolved_model,
            token_type="completion",
            count=usage.completion_tokens,
        )
        add_tokens(
            provider=route.provider,
            model=route.resolved_model,
            token_type="total",
            count=usage.total_tokens,
        )
    add_cost_eur(
        provider=route.provider,
        model=route.resolved_model,
        cost_eur=getattr(accounting_result, "actual_cost_eur", None),
    )


def _record_provider_error_metrics(
    *,
    route: RouteResolutionResult,
    provider_error: ProviderError,
) -> None:
    if isinstance(provider_error, ProviderHTTPError):
        increment_provider_http_error(
            provider=route.provider,
            endpoint="chat.completions",
            upstream_status_code=provider_error.upstream_status_code,
        )
    if provider_error.diagnostic is not None:
        increment_provider_diagnostic_generated(
            provider=route.provider,
            endpoint="chat.completions",
        )
