"""Helpers for OpenAI-compatible provider SSE streaming."""

from __future__ import annotations

import json
import re
import copy
import hashlib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Mapping

from slaif_gateway.services.openai_web_search_contract import validate_web_search_action
from slaif_gateway.providers.responses_text_stream import ResponsesTextStreamValidator


RESPONSES_TEXT_STREAM_EVENT_TYPES = frozenset(
    {
        "response.created",
        "response.in_progress",
        "response.output_text.delta",
    }
)
RESPONSES_CODEX_STREAM_EVENT_TYPES = frozenset(
    {
        *RESPONSES_TEXT_STREAM_EVENT_TYPES,
        "response.output_item.added",
        "response.output_item.done",
        "response.function_call_arguments.delta",
        "response.function_call_arguments.done",
        "response.custom_tool_call_input.delta",
        "response.reasoning_summary_part.added",
        "response.reasoning_summary_text.delta",
        "response.reasoning_summary_text.done",
        "response.reasoning_text.delta",
        "response.reasoning_part.added",
        "response.reasoning_part.done",
        "response.reasoning_text.done",
        "response.content_part.added",
        "response.content_part.done",
        "response.output_text.done",
        "response.completed",
        "response.incomplete",
    }
)
RESPONSES_PROVIDER_FAILURE_EVENT_TYPES = frozenset(
    {"response.failed", "response.incomplete", "error"}
)


def responses_terminal_payload(
    payload: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    """Extract terminal usage without treating output exhaustion as success text."""
    if (
        not isinstance(payload, Mapping)
        or not isinstance(payload.get("type"), str)
        or payload.get("type") not in {"response.completed", "response.incomplete"}
    ):
        return None
    response = payload.get("response")
    return response if isinstance(response, Mapping) else None


def is_output_limited_response(payload: Mapping[str, Any] | None) -> bool:
    """Recognize both canonical and vLLM output-limit terminal representations."""
    response = responses_terminal_payload(payload)
    return (
        response is not None
        and response.get("status") == "incomplete"
        and response.get("incomplete_details") == {"reason": "max_output_tokens"}
    )

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$")
_MAX_STREAM_DELTA_BYTES = 65_536
_MAX_STREAM_ITEM_TEXT_BYTES = 1_048_576
_MAX_STREAM_CUMULATIVE_ITEM_BYTES = 1_048_576
_MAX_STREAM_ENCRYPTED_REASONING_ITEM_BYTES = 262_144
_MAX_STREAM_ENCRYPTED_REASONING_BYTES = 1_048_576
_MAX_STREAM_CONTENT_PARTS = 64
_MAX_STREAM_INDEX = 1_000_000
_MAX_STREAM_TOKEN_COUNT = 2**63 - 1
_MAX_WEB_SEARCH_EVIDENCE_EVENTS = 256
# Public names used by the Local-owned transport derivation; the underlying
# semantic limits remain source constants and are not route configurable.
MAX_CODEX_TYPED_RESPONSE_DELTA_BYTES = _MAX_STREAM_DELTA_BYTES
# The exact Codex/Local terminal permits at most three output items with one
# MiB of aggregate content/arguments each.  One additional MiB covers the
# bounded response envelope; individual delta/item events remain bounded by
# the existing one-MiB semantic item limits.
MAX_CODEX_TYPED_RESPONSE_SEMANTIC_BYTES = 4 * _MAX_STREAM_CUMULATIVE_ITEM_BYTES
MAX_CODEX_TYPED_RESPONSE_OUTPUT_ITEMS = 3
MAX_CODEX_TYPED_RESPONSE_OUTPUT_BYTES = 3 * _MAX_STREAM_CUMULATIVE_ITEM_BYTES
_MAX_CODEX_RESPONSE_ENVELOPE_BYTES = _MAX_STREAM_CUMULATIVE_ITEM_BYTES
# These are the exact serialized vLLM 0.27.1 ResponsesResponse field names
# admitted by the exact Codex/Local profile.  ``output`` and ``usage`` have
# their own validators; every other value is bounded by the serialized-envelope
# ceiling below.  The source pin and type/default classes are in the content-
# free fixture under tests/fixtures/codex/0.149.0/.
_CODEX_RESPONSE_ENVELOPE_FIELDS = frozenset(
    {
        "id",
        "created_at",
        "incomplete_details",
        "instructions",
        "metadata",
        "model",
        "object",
        "output",
        "parallel_tool_calls",
        "temperature",
        "text",
        "tool_choice",
        "tools",
        "top_p",
        "background",
        "max_output_tokens",
        "max_tool_calls",
        "previous_response_id",
        "prompt",
        "reasoning",
        "service_tier",
        "status",
        "top_logprobs",
        "truncation",
        "usage",
        "user",
        "presence_penalty",
        "frequency_penalty",
        "kv_transfer_params",
        "ec_transfer_params",
        "input_messages",
        "output_messages",
    }
)
_ITEM_STATUSES = frozenset({"in_progress", "completed", "incomplete"})
_MESSAGE_PHASES = frozenset({"commentary", "final_answer"})


@dataclass(frozen=True, slots=True)
class ResponsesStreamValidationProfile:
    """Request-scoped permission profile for typed Responses SSE validation."""

    codex_streaming_tool_events: bool = False
    codex_0149_function_tool_events: bool = False
    zero_argument_function_names: frozenset[str] = frozenset()
    codex_encrypted_reasoning_replay: bool = False
    declared_client_tools: frozenset[tuple[str, str, str]] = frozenset()
    web_search: bool = False
    web_search_max_tool_calls: int | None = None
    codex_reasoning_events: bool = False
    custom_client_tools: frozenset[tuple[str, str, str]] = frozenset({("functions", "exec", "custom")})
    allow_sparse_visible_reasoning: bool = False
    # Selected native profiles whose captured visible reasoning lifecycle
    # omits the ``content`` key on done items and the ``summary`` key on
    # added items (OpenCode 1.19.3). Legacy profiles keep both keys
    # required and byte-identical.
    allow_empty_visible_reasoning: bool = False
    allow_sparse_function_events: bool = False
    allow_idless_encrypted_reasoning: bool = False
    # Selected native profiles whose pinned SDK wire requires a valid
    # output_index on every response.output_item.added/done event.
    require_output_indices: bool = False
    # Qualified native wire repair (selected OpenCode 1.19.3 profile paired
    # with the registered openai-compatible server only): an ABSENT
    # output_index on response.output_item added/done events is assigned
    # from unambiguous contiguous added ordering (added) or the already
    # validated same item ID's index (done).  Supplied indexes, every
    # older/default profile, and all other validation checks retain their
    # existing behavior; ambiguous positions fail closed.
    repair_missing_output_indices: bool = False
    # Selected native profile (OpenCode 1.19.3): the captured visible
    # reasoning lifecycle closes each summary part with
    # ``response.reasoning_summary_part.done``.  Every other profile keeps
    # the baseline denial of this Codex dialect closure event.
    allow_reasoning_summary_part_done: bool = False
    # Selected native profile (OpenCode 1.19.3): the qualified native
    # profile validates the standard function-argument closure
    # (``response.function_call_arguments.done``) when emitted by a
    # provider.  This client fact routes that closure to the full
    # arguments/name/lifecycle done validator on every native pair;
    # position semantics come from ``require_output_indices`` and
    # missing-position repair stays the separate compat-pair gate.
    # Legacy profiles keep the baseline sparse-flag-only routing.
    allow_function_arguments_done: bool = False
    # Ordinary route-supported text/visible-reasoning lifecycles, independent
    # of Codex tools and replay. Tool-bearing and hosted profiles retain their
    # own validators; absence keeps the historical minimal internal profile.
    text_lifecycle_events: bool = False


@dataclass(slots=True)
class _StreamItemState:
    item_type: str
    namespace: str | None
    name: str | None
    call_id: str | None
    delta_text: str = ""
    encrypted_reasoning: bool = False


@dataclass(frozen=True, slots=True, repr=False)
class CodexReplayStreamCandidate:
    """Transient validated IDs for immediate post-accounting HMAC persistence."""

    item_kind: str
    item_id: str | None
    call_id: str | None
    tool_namespace: str | None
    tool_name: str | None
    encrypted_content: str | None = None


class ResponsesStreamEventValidator:
    """Validate one Responses stream incrementally without persisting payloads."""

    def __init__(self, profile: ResponsesStreamValidationProfile) -> None:
        self._profile = profile
        self._ordinary_text_events = (
            profile.text_lifecycle_events
            and not profile.codex_streaming_tool_events
            and not profile.codex_reasoning_events
            and not profile.web_search
        )
        self._ordinary_text_stream = ResponsesTextStreamValidator(
            max_delta_bytes=_MAX_STREAM_DELTA_BYTES,
            max_text_bytes=_MAX_STREAM_CUMULATIVE_ITEM_BYTES,
            max_parts=_MAX_STREAM_CONTENT_PARTS,
            max_items=_MAX_STREAM_CONTENT_PARTS,
            max_index=_MAX_STREAM_INDEX,
            require_output_indices=profile.require_output_indices,
        )
        self._active_items: dict[str, _StreamItemState] = {}
        self._seen_item_ids: set[str] = set()
        self._seen_call_ids: set[str] = set()
        self._reasoning_deltas: dict[tuple[str, str, int], str] = {}
        self._reasoning_output_indices: dict[str, int] = {}
        self._reasoning_parts_added: set[tuple[str, int]] = set()
        self._reasoning_delta_seen: set[tuple[str, int]] = set()
        self._reasoning_text_done: set[tuple[str, int]] = set()
        self._reasoning_parts_done: set[tuple[str, int]] = set()
        self._reasoning_output_done: set[str] = set()
        self._message_output_indices: dict[str, int] = {}
        self._message_parts_added: set[tuple[str, int]] = set()
        self._message_delta_seen: set[tuple[str, int]] = set()
        self._message_text_deltas: dict[tuple[str, int], str] = {}
        self._message_text_done: set[tuple[str, int]] = set()
        self._message_parts_done: set[tuple[str, int]] = set()
        self._message_output_done: set[str] = set()
        self._function_output_indices: dict[str, int] = {}
        # Populated only for require_output_indices profiles: every index
        # the pinned SDK assigns stays occupied for the response lifetime.
        self._used_output_indices: set[int] = set()
        # repair_missing_output_indices bookkeeping: whether any event on
        # this stream received a repaired index, plus the exact repaired
        # JSON of the most recent validated event so the wire path can
        # encode the validated copy into the outgoing SSE bytes (consumed
        # once per event; no translation facts are persisted).
        self._repaired_output_indices: bool = False
        self._last_repaired_payload: Mapping[str, Any] | None = None
        self._function_arguments_done: set[str] = set()
        self._function_output_done: set[str] = set()
        self._function_delta_seen: set[str] = set()
        self._function_done_states: dict[str, _StreamItemState] = {}
        self._codex_output_items_started = 0
        self._strict_response_id: str | None = None
        self._strict_response_completed = False
        self._strict_last_sequence: int | None = None
        self._safe_event_counts: Counter[str] = Counter()
        self._safe_event_bytes: Counter[str] = Counter()
        self._encrypted_reasoning_bytes = 0
        self._replay_reference_candidates: list[CodexReplayStreamCandidate] = []
        self._output_limit_terminal_received = False
        self._progress_response_id: str | None = None
        self._last_observed_sequence: int | None = None
        self._incomplete_item_ids: set[str] = set()
        self._finished_tool_fingerprints: dict[str, str] = {}
        # The evidence window is a bounded state machine input, never an unbounded
        # copy of provider events.  Payload content is discarded at the boundary.
        configured_cap = profile.web_search_max_tool_calls or 1
        self._web_search_event_limit = min(
            _MAX_WEB_SEARCH_EVIDENCE_EVENTS,
            max(8, configured_cap * 8 + 8),
        )
        self._web_search_event_count = 0
        self._web_search_evidence: list[dict[str, object]] = []
        self._web_search_seen_sequences: set[int] = set()

    @property
    def profile(self) -> ResponsesStreamValidationProfile:
        return self._profile

    def safe_evidence(self) -> dict[str, dict[str, int]]:
        """Return content-free, identifier-free event category evidence."""
        return {
            "event_counts": dict(sorted(self._safe_event_counts.items())),
            "event_bytes": dict(sorted(self._safe_event_bytes.items())),
        }

    def take_replay_reference_candidates(self) -> tuple[CodexReplayStreamCandidate, ...]:
        """Move validated IDs to the immediate HMAC step and clear validator state."""

        candidates = tuple(self._replay_reference_candidates)
        self._replay_reference_candidates.clear()
        return candidates

    @property
    def repaired_output_indices(self) -> bool:
        """Whether any event on this stream received a repaired output index."""
        return self._repaired_output_indices

    def take_repaired_payload(self) -> Mapping[str, Any] | None:
        """Return the exact repaired JSON of the last validated event, once.

        The wire path re-encodes this mapping into the outgoing SSE bytes so
        the forwarded event is byte-identical to the validated copy.
        """
        repaired = self._last_repaired_payload
        self._last_repaired_payload = None
        return repaired

    def take_web_search_evidence(self) -> tuple[dict[str, object], ...]:
        """Return bounded content-free web-search lifecycle evidence."""
        evidence = tuple(self._web_search_evidence)
        self._web_search_evidence.clear()
        return evidence

    def validate(self, payload: Mapping[str, Any] | None) -> bool:
        """Keep provider status intact while validating a bounded terminal."""
        # A repaired payload is only ever the exact JSON of the most recent
        # VALIDATED event; clear it on every entry so early returns and
        # rejected candidates never leave a stale value behind.
        self._last_repaired_payload = None
        if not isinstance(payload, Mapping) or not isinstance(payload.get("type"), str):
            return False
        # Terminal order consistency for streams with derived indexes must
        # run BEFORE the output-limit/incomplete early returns so a
        # contradictory terminal is rejected on every path.  Both terminal
        # representations are covered: response.completed and the
        # response.incomplete output-limit terminal.  The original
        # incomplete safety (no pending item completion) is preserved by
        # the early return below.
        if (
            self._repaired_output_indices
            and isinstance(payload, Mapping)
            and payload.get("type") in {"response.completed", "response.incomplete"}
            and not self._validate_repaired_terminal_output_order(payload)
        ):
            return False
        if self._output_limit_terminal_received:
            return False
        if is_output_limited_response(payload):
            assert isinstance(payload, Mapping)
            valid = self._validate_output_limit_terminal(payload)
            if valid:
                self._output_limit_terminal_received = True
                self._safe_event_counts[str(payload["type"])] += 1
            return valid
        if (
            isinstance(payload, Mapping)
            and payload.get("type") == "response.completed"
            and self._incomplete_item_ids
        ):
            return False
        original = payload
        if (
            isinstance(payload, Mapping)
            and payload.get("type") == "response.completed"
            and isinstance(payload.get("response"), Mapping)
            and payload["response"].get("status") == "incomplete"
        ):
            return False
        # Strict legacy message lifecycles use the same bounded content shape
        # when generation stops early. Validate a private status-normalized
        # copy; forward the untouched provider item and never grant it replay.
        if isinstance(payload, Mapping) and payload.get("type") == "response.output_item.done":
            item = payload.get("item")
            if (
                isinstance(item, Mapping) and item.get("status") == "incomplete"
                and not self._ordinary_text_events
            ):
                payload = copy.deepcopy(dict(payload))
                payload["item"]["status"] = "completed"
        # Qualified native position repair is derived from the ORIGINAL
        # provider copy so the repaired wire bytes preserve the provider
        # item status; the private status-normalized copy above stays
        # validation-only.  The repaired index is applied to the
        # validation copy, and the original-status repaired payload is
        # cached only after validation succeeds.
        repaired = None
        if self._profile.repair_missing_output_indices:
            repaired = self._normalize_missing_output_index(original)
            if repaired is not None:
                validation_payload = dict(payload)
                validation_payload["output_index"] = repaired["output_index"]
                payload = validation_payload
        valid = self._validate_event(payload)
        if valid and repaired is not None:
            self._repaired_output_indices = True
            self._last_repaired_payload = repaired
        if valid and isinstance(original, Mapping):
            if original.get("type") == "response.created":
                response = original.get("response")
                if isinstance(response, Mapping) and isinstance(response.get("id"), str):
                    self._progress_response_id = response["id"]
            sequence = original.get("sequence_number")
            if type(sequence) is int:
                self._last_observed_sequence = max(
                    self._last_observed_sequence if self._last_observed_sequence is not None else -1,
                    sequence,
                )
            item = original.get("item")
            if (
                original.get("type") == "response.output_item.done"
                and isinstance(item, Mapping)
                and item.get("type") in {"function_call", "custom_tool_call"}
                and isinstance(item.get("id"), str)
                and len(self._finished_tool_fingerprints) < MAX_CODEX_TYPED_RESPONSE_OUTPUT_ITEMS
            ):
                self._finished_tool_fingerprints[item["id"]] = _tool_item_fingerprint(item)
            if (
                original.get("type") == "response.output_item.done"
                and isinstance(item, Mapping)
                and item.get("status") == "incomplete"
                and isinstance(item.get("id"), str)
            ):
                self._incomplete_item_ids.add(item["id"])
                self._replay_reference_candidates = [
                    candidate for candidate in self._replay_reference_candidates
                    if candidate.item_id != item["id"]
                ]
        return valid

    def _validate_output_limit_terminal(self, payload: Mapping[str, Any]) -> bool:
        # Hosted-tool settlement has an independent authoritative evidence law.
        if self._profile.web_search:
            return False
        if self._ordinary_text_events:
            response = payload.get("response")
            if not isinstance(response, Mapping):
                return False
            usage = response.get("usage")
            if (
                not _bounded_identifier(response.get("id"), required=True)
                or not isinstance(response.get("output"), list)
                or not isinstance(usage, Mapping)
                or not _validate_completed_usage(usage)
                or usage["input_tokens"] + usage["output_tokens"] != usage["total_tokens"]
            ):
                return False
            return self._ordinary_text_stream.validate(payload)
        if not _only_fields(payload, {"type", "response", "sequence_number"}):
            return False
        response = payload["response"]
        envelope = dict(response)
        if envelope.get("error") is None:
            envelope.pop("error", None)
        if (
            not _bounded_identifier(response.get("id"), required=True)
            or not _validate_codex_response_envelope(envelope)
            or (
                self._progress_response_id is not None
                and response["id"] != self._progress_response_id
            )
            or not _optional_index(payload, "sequence_number")
        ):
            return False
        sequence = payload.get("sequence_number")
        if type(sequence) is int and (
            self._last_observed_sequence is not None
            and sequence <= self._last_observed_sequence
        ):
            return False
        usage = response.get("usage")
        if (
            not isinstance(usage, Mapping)
            or not _validate_completed_usage(
                usage, strict_vllm_responses=self._profile.codex_reasoning_events
            )
            or usage["input_tokens"] + usage["output_tokens"] != usage["total_tokens"]
        ):
            return False
        output = response.get("output")
        if not isinstance(output, list) or len(output) > MAX_CODEX_TYPED_RESPONSE_OUTPUT_ITEMS:
            return False
        shape_validator = ResponsesStreamEventValidator(self._profile)
        total_bytes = 0
        for item in output:
            try:
                total_bytes += len(json.dumps(item, ensure_ascii=True, allow_nan=False).encode("utf-8"))
            except (TypeError, ValueError, UnicodeError):
                return False
            if total_bytes > MAX_CODEX_TYPED_RESPONSE_OUTPUT_BYTES:
                return False
            if not isinstance(item, Mapping):
                return False
            if self._profile.codex_reasoning_events:
                normalized = copy.deepcopy(dict(item))
                if normalized.get("status") == "incomplete":
                    normalized["status"] = "completed"
                if not _validate_codex_completed_output_item(
                    normalized,
                    allow_function_call=self._profile.codex_0149_function_tool_events,
                    function_states=self._function_done_states,
                ):
                    return False
            else:
                state = shape_validator._validate_item_shape(
                    item, event_type="response.output_item.done"
                )
                if state is None:
                    return False
                if state.item_type in {"function_call", "custom_tool_call"}:
                    item_id = item.get("id")
                    if not self._profile.codex_streaming_tool_events or item_id not in self._seen_item_ids:
                        return False
                    active = self._active_items.get(item_id)
                    if active is None and self._finished_tool_fingerprints.get(item_id) != _tool_item_fingerprint(item):
                        return False
                    if active is not None and (
                        not _same_stream_item(active, state)
                        or item.get("arguments" if state.item_type == "function_call" else "input")
                        != active.delta_text
                        or item.get("status") != "incomplete"
                    ):
                        return False
        if self._profile.codex_reasoning_events:
            if self._strict_response_id is None or not _required_index(payload, "sequence_number"):
                return False
            if not self._accept_strict_sequence(payload):
                return False
            self._strict_response_completed = True
        return True

    def _validate_event(self, payload: Mapping[str, Any] | None) -> bool:
        """Return whether one event is allowed by this request's gated profile."""
        if not isinstance(payload, Mapping):
            return False
        event_type = payload.get("type")
        if not isinstance(event_type, str):
            return False
        if event_type in RESPONSES_PROVIDER_FAILURE_EVENT_TYPES:
            return False
        if self._profile.web_search:
            valid = self._validate_web_search_event(payload, event_type)
            if valid:
                self._safe_event_counts[event_type] += 1
                self._safe_event_bytes[event_type] += _event_generated_bytes(payload)
            return valid
        if self._profile.codex_reasoning_events:
            function_item_event = (
                event_type in {"response.output_item.added", "response.output_item.done"}
                and isinstance(payload.get("item"), Mapping)
                and payload["item"].get("type") == "function_call"
            )
            function_argument_event = event_type in {
                "response.function_call_arguments.delta",
                "response.function_call_arguments.done",
            }
            if self._profile.codex_0149_function_tool_events and (
                function_item_event or function_argument_event
            ):
                valid = self._validate_codex_function_event(payload, event_type)
            elif event_type in {"response.output_item.added", "response.output_item.done"}:
                item = payload.get("item")
                if isinstance(item, Mapping) and item.get("type") == "message":
                    valid = self._validate_codex_message_output_item(payload, event_type)
                else:
                    valid = self._validate_codex_reasoning_output_item(payload, event_type)
            elif event_type in {
                "response.reasoning_part.added",
                "response.reasoning_part.done",
            }:
                valid = self._validate_reasoning_part_event(payload, event_type)
            elif event_type in {
                "response.reasoning_text.delta",
                "response.reasoning_text.done",
            }:
                valid = self._validate_reasoning_event(payload, event_type, strict_codex=True)
            elif event_type in {"response.content_part.added", "response.content_part.done"}:
                valid = self._validate_codex_message_content_part(payload, event_type)
            elif event_type in {"response.output_text.delta", "response.output_text.done"}:
                valid = self._validate_codex_message_text_event(payload, event_type)
            elif event_type in {"response.created", "response.in_progress", "response.completed"}:
                valid = self._validate_codex_response_event(payload, event_type)
            else:
                # This exact Codex profile is not a general tool compatibility
                # switch.  Function, custom, and hosted-tool items cannot be
                # smuggled into the reasoning/message lifecycle.
                return False
            if valid:
                self._safe_event_counts[event_type] += 1
                self._safe_event_bytes[event_type] += _event_generated_bytes(payload)
            return valid
        if not self._profile.codex_streaming_tool_events:
            if self._profile.text_lifecycle_events:
                return self._ordinary_text_stream.validate(payload)
            return self._validate_existing_text_event(payload, event_type)
        if (
            event_type == "response.reasoning_summary_part.done"
            and self._profile.allow_reasoning_summary_part_done
        ):
            # The summary-part closure event is scoped to the selected
            # OpenCode native profile by its own qualified wire property;
            # every other profile keeps the baseline denial of this Codex
            # dialect event.
            valid = self._validate_codex_event(payload, event_type)
            if valid:
                self._safe_event_counts[event_type] += 1
                self._safe_event_bytes[event_type] += _event_generated_bytes(payload)
            return valid
        if event_type not in RESPONSES_CODEX_STREAM_EVENT_TYPES:
            return False

        valid = self._validate_codex_event(payload, event_type)
        if valid:
            self._safe_event_counts[event_type] += 1
            self._safe_event_bytes[event_type] += _event_generated_bytes(payload)
        return valid

    def _validate_web_search_event(self, payload: Mapping[str, Any], event_type: str) -> bool:
        """Validate and retain only bounded lifecycle facts, never event content."""
        if self._web_search_event_count >= self._web_search_event_limit:
            return False
        self._web_search_event_count += 1
        if event_type in RESPONSES_TEXT_STREAM_EVENT_TYPES:
            return self._validate_existing_text_event(payload, event_type)
        sequence = payload.get("sequence_number")
        if type(sequence) is not int or sequence < 0 or sequence > _MAX_STREAM_INDEX:
            return False
        if sequence in self._web_search_seen_sequences:
            return False
        self._web_search_seen_sequences.add(sequence)
        if event_type == "response.completed":
            response = payload.get("response")
            if not isinstance(response, Mapping) or response.get("status") != "completed":
                return False
            usage = response.get("usage")
            if not isinstance(usage, Mapping):
                return False
            safe_usage = {
                field: usage[field]
                for field in (
                    "input_tokens",
                    "output_tokens",
                    "total_tokens",
                    "prompt_tokens",
                    "completion_tokens",
                )
                if type(usage.get(field)) is int and usage[field] >= 0
            }
            self._web_search_evidence.append(
                {
                    "type": event_type,
                    "sequence_number": sequence,
                    "response": {"status": "completed", "usage": safe_usage},
                }
            )
            return True
        if event_type.startswith("response.web_search_call."):
            item_id = payload.get("item_id")
            index = payload.get("output_index")
            if not _bounded_identifier(item_id, required=True) or not _valid_index(index):
                return False
            if event_type.rsplit(".", 1)[-1] not in {
                "in_progress",
                "searching",
                "completed",
                "failed",
            }:
                return False
            self._web_search_evidence.append(
                {
                    "type": event_type,
                    "item_id": item_id,
                    "output_index": index,
                    "sequence_number": sequence,
                }
            )
            return True
        if event_type in {"response.output_item.added", "response.output_item.done"}:
            item = payload.get("item")
            if not isinstance(item, Mapping):
                return False
            if item.get("type") == "message":
                return _validate_assistant_message_item(item)
            if item.get("type") != "web_search_call":
                return False
            if event_type == "response.output_item.added":
                return False
            item_id = item.get("id")
            index = payload.get("output_index")
            status = item.get("status")
            action = item.get("action")
            if not isinstance(item_id, str) or not item_id or type(index) is not int or index < 0:
                return False
            if status not in {"completed", "in_progress", "searching", "failed"}:
                return False
            if not validate_web_search_action(action):
                return False
            self._web_search_evidence.append(
                {
                    "type": event_type,
                    "output_index": index,
                    "sequence_number": sequence,
                    "item": {
                        "type": "web_search_call",
                        "id": item_id,
                        "status": status,
                        "output_index": index,
                        "sequence_number": sequence,
                        # The provider action was validated above; persist only
                        # its content-free canonical type for accounting.
                        "action": {"type": action["type"]},
                    },
                }
            )
            return True
        return False

    def _validate_existing_text_event(
        self,
        payload: Mapping[str, Any],
        event_type: str,
    ) -> bool:
        if event_type == "response.completed":
            return isinstance(payload.get("response"), Mapping)
        if event_type not in RESPONSES_TEXT_STREAM_EVENT_TYPES:
            return False
        if event_type == "response.output_text.delta":
            return isinstance(payload.get("delta"), str)
        return True

    def _validate_codex_event(self, payload: Mapping[str, Any], event_type: str) -> bool:
        if event_type in {"response.created", "response.in_progress"}:
            return _validate_response_progress_event(payload)
        if event_type == "response.completed":
            return _validate_response_completed_event(payload)
        if event_type == "response.output_text.delta":
            return _validate_delta_event(payload, require_item=False)
        if event_type in {
            "response.function_call_arguments.delta",
            "response.custom_tool_call_input.delta",
        }:
            return self._validate_tool_delta(payload, event_type)
        if (event_type == "response.function_call_arguments.done"
                and (self._profile.allow_sparse_function_events
                     or self._profile.allow_function_arguments_done)):
            # The selected native client fact (every native pair) reuses
            # the same full arguments/name/lifecycle done validator as
            # the legacy sparse flag; on require_output_indices profiles
            # its index semantics become required+registered-match inside
            # the validator.  The legacy sparse flag/behavior is
            # unchanged.
            return self._validate_sparse_function_arguments_done(payload)
        if event_type in {
            "response.reasoning_summary_part.added",
            "response.reasoning_summary_part.done",
            "response.reasoning_summary_text.delta",
            "response.reasoning_summary_text.done",
            "response.reasoning_text.delta",
        }:
            return self._validate_reasoning_event(payload, event_type)
        if event_type in {"response.reasoning_part.added", "response.reasoning_part.done"}:
            return True
        if event_type == "response.reasoning_text.done":
            return self._validate_reasoning_event(payload, event_type)
        if event_type in {"response.content_part.added", "response.content_part.done"}:
            return True
        if event_type == "response.output_text.done":
            return True
        if event_type in {"response.output_item.added", "response.output_item.done"}:
            return self._validate_output_item(payload, event_type)
        return False

    def _validate_repaired_terminal_output_order(
        self, payload: Mapping[str, Any]
    ) -> bool:
        """Terminal order consistency for streams with derived indexes.

        Once any output index on this stream was derived by
        ``repair_missing_output_indices``, the terminal ``output`` list
        (both the ``response.completed`` and the ``response.incomplete``
        output-limit terminal) must agree exactly with the registered
        item ID -> index ordering: the same IDs, each at its registered
        position, with no extras and no gaps.  A contradictory terminal
        is rejected; output is never reordered to hide the
        inconsistency and no pending item is completed.  Streams without
        derived indexes keep the legacy terminal behavior unchanged.
        """
        response = payload.get("response")
        if not isinstance(response, Mapping):
            return False
        output = response.get("output")
        if not isinstance(output, list):
            return False
        if len(output) != len(self._function_output_indices):
            return False
        for index, item in enumerate(output):
            if not isinstance(item, Mapping):
                return False
            item_id = item.get("id")
            if not isinstance(item_id, str):
                return False
            if self._function_output_indices.get(item_id) != index:
                return False
        return True

    def _normalize_missing_output_index(
        self, payload: Mapping[str, Any] | None
    ) -> Mapping[str, Any] | None:
        """Assign an absent output_index from unambiguous stream state.

        Used only for the qualified native wire (see
        ``repair_missing_output_indices``).  A supplied index is never
        overwritten.  A missing ``added`` position is assigned only when
        every previously used index forms the contiguous block ``0..n-1``;
        a missing ``done`` or tool-argument ``delta``/``done`` position
        reuses the already validated index of the same item ID (argument
        events carry it at the top-level ``item_id``).  Any ambiguity
        (unknown/missing/invalid ID, non-contiguous occupancy, duplicate
        item, unregistered argument item) returns ``None`` so the original
        event fails closed at the required-index check.  No IDs or call
        identities are invented and no validator state is modified.
        """
        if not isinstance(payload, Mapping):
            return None
        event_type = payload.get("type")
        if event_type in {
            "response.function_call_arguments.delta",
            "response.function_call_arguments.done",
        }:
            # Argument events reference the validated registration by
            # top-level item_id; only that registration's existing index
            # may be reused.  An unknown/orphan/unregistered ID (or an
            # ambiguous state) returns None and stays rejected.
            if "output_index" in payload:
                return None
            item_id = payload.get("item_id")
            if not isinstance(item_id, str) or not item_id:
                return None
            index = self._function_output_indices.get(item_id)
            if index is None:
                return None
            repaired = dict(payload)
            repaired["output_index"] = index
            return repaired
        if event_type not in {"response.output_item.added", "response.output_item.done"}:
            return None
        if "output_index" in payload:
            return None
        item = payload.get("item")
        if not isinstance(item, Mapping):
            return None
        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id:
            return None
        if event_type == "response.output_item.done":
            # Reuse the index registered by the validated added event for
            # this same item ID; an unregistered ID is an orphan/duplicate
            # and stays rejected.
            index = self._function_output_indices.get(item_id)
            if index is None:
                return None
        else:
            if item_id in self._seen_item_ids:
                return None
            if self._used_output_indices != set(range(len(self._used_output_indices))):
                # A gap means the producer's ordering is ambiguous; do not
                # hide it by inventing a position.
                return None
            index = len(self._used_output_indices)
        repaired = dict(payload)
        repaired["output_index"] = index
        return repaired

    def _validate_output_item(self, payload: Mapping[str, Any], event_type: str) -> bool:
        if not _only_fields(payload, {"type", "output_index", "item", "sequence_number"}):
            return False
        # The pinned OpenCode SDK wire requires a valid output_index on
        # every output-item event; other profiles keep it optional.
        index_check = (
            _required_index if self._profile.require_output_indices else _optional_index
        )
        if not index_check(payload, "output_index") or not _optional_index(
            payload, "sequence_number"
        ):
            return False
        item = payload.get("item")
        state = self._validate_item_shape(item, event_type=event_type)
        if state is None or not isinstance(item, Mapping):
            return False
        item_id = item.get("id")
        if not _bounded_identifier(item_id, required=False):
            return False
        if event_type == "response.output_item.added" and not isinstance(item_id, str):
            return False
        if event_type == "response.output_item.done" and not isinstance(item_id, str):
            if state.item_type in {"function_call", "custom_tool_call"}:
                return False
            if state.item_type == "reasoning" and self._profile.codex_encrypted_reasoning_replay:
                # Observed provider added/done items carry real IDs; the
                # pinned SDK drops IDs only on request-side replay, which
                # input eligibility covers separately. Provider output
                # without an ID fails closed on every encrypted-replay
                # profile.
                return False

        if self._profile.require_output_indices and event_type == (
            "response.output_item.done"
        ):
            # The pinned native wire assigns the output index on added and
            # every accepted added item registers its ID at that index, so
            # a done without that registration is an orphan (never added)
            # or a duplicate; both fail closed.  Legacy sparse paths without
            # required indexes keep their existing behavior.
            stored = (
                self._function_output_indices.get(item_id)
                if isinstance(item_id, str)
                else None
            )
            if stored is None:
                return False
            if stored != payload["output_index"]:
                return False

        if isinstance(item_id, str):
            active = self._active_items.get(item_id)
            if (
                event_type == "response.output_item.done"
                and self._profile.allow_sparse_visible_reasoning
                and state.item_type == "reasoning"
                and not state.encrypted_reasoning
                and active is None
            ):
                return False
            if event_type == "response.output_item.added":
                if item_id in self._seen_item_ids:
                    return False
                if state.call_id is not None and state.call_id in self._seen_call_ids:
                    return False
                if self._profile.require_output_indices:
                    if payload["output_index"] in self._used_output_indices:
                        return False
                    self._used_output_indices.add(payload["output_index"])
                    self._function_output_indices[item_id] = payload["output_index"]
                self._seen_item_ids.add(item_id)
                if state.call_id is not None:
                    self._seen_call_ids.add(state.call_id)
                self._active_items[item_id] = state
                if (self._profile.allow_sparse_function_events
                        and state.item_type == "function_call" and "output_index" in payload):
                    self._function_output_indices[item_id] = payload["output_index"]
                return True
            if active is not None:
                if not _same_stream_item(active, state):
                    return False
                if (active.delta_text or item_id in self._function_arguments_done) and state.item_type in {"function_call", "custom_tool_call"}:
                    final_text = item.get(
                        "arguments" if state.item_type == "function_call" else "input"
                    )
                    if final_text != active.delta_text:
                        return False
                del self._active_items[item_id]
                self._capture_replay_candidate(
                    item_id=item_id,
                    state=state,
                    encrypted_content=(
                        item.get("encrypted_content")
                        if (
                            state.item_type == "reasoning"
                            and self._profile.allow_idless_encrypted_reasoning
                        )
                        else None
                    ),
                )
                return True
            if item_id in self._seen_item_ids:
                return False
            self._seen_item_ids.add(item_id)

        if state.call_id is not None:
            if state.call_id in self._seen_call_ids:
                return False
            self._seen_call_ids.add(state.call_id)
        if event_type == "response.output_item.done":
            if isinstance(item_id, str):
                self._capture_replay_candidate(
                    item_id=item_id,
                    state=state,
                    encrypted_content=(
                        item.get("encrypted_content")
                        if (
                            state.item_type == "reasoning"
                            and self._profile.allow_idless_encrypted_reasoning
                        )
                        else None
                    ),
                )
        return True

    def _validate_item_shape(
        self,
        item: Any,
        *,
        event_type: str,
    ) -> _StreamItemState | None:
        if not isinstance(item, Mapping):
            return None
        item_type = item.get("type")
        if item_type == "function_call":
            allowed = {
                "type",
                "id",
                "status",
                "namespace",
                "name",
                "arguments",
                "call_id",
            }
            text_field = "arguments"
            expected_type = "function"
        elif item_type == "custom_tool_call":
            allowed = {
                "type",
                "id",
                "status",
                "namespace",
                "name",
                "input",
                "call_id",
            }
            text_field = "input"
            expected_type = "custom"
        elif item_type == "message":
            if not _validate_assistant_message_item(item):
                return None
            return _StreamItemState("message", None, None, None)
        elif item_type == "reasoning":
            encrypted_bytes = _validate_reasoning_item(
                item,
                event_type=event_type,
                encrypted_replay=self._profile.codex_encrypted_reasoning_replay,
                allow_visible_reasoning=self._profile.allow_sparse_visible_reasoning,
                allow_idless=self._profile.allow_idless_encrypted_reasoning,
                allow_empty_visible=self._profile.allow_empty_visible_reasoning,
            )
            if encrypted_bytes is None:
                return None
            if encrypted_bytes:
                if (
                    self._encrypted_reasoning_bytes + encrypted_bytes
                    > _MAX_STREAM_ENCRYPTED_REASONING_BYTES
                ):
                    return None
                self._encrypted_reasoning_bytes += encrypted_bytes
            return _StreamItemState(
                "reasoning", None, None, None, encrypted_reasoning=bool(encrypted_bytes)
            )
        else:
            return None

        if not _only_fields(item, allowed):
            return None
        if not _optional_item_status(item):
            return None
        call_id = item.get("call_id")
        name = item.get("name")
        namespace = item.get("namespace")
        text_value = item.get(text_field)
        if not _bounded_identifier(call_id, required=True):
            return None
        if not isinstance(name, str) or not _bounded_utf8(name, 256, nonempty=True):
            return None
        if namespace is not None and (
            not isinstance(namespace, str) or not _bounded_utf8(namespace, 256, nonempty=True)
        ):
            return None
        if not isinstance(text_value, str) or not _bounded_utf8(
            text_value, _MAX_STREAM_ITEM_TEXT_BYTES
        ):
            return None
        resolved = self._resolve_declared_tool(namespace, name, expected_type)
        if resolved is None:
            return None
        resolved_namespace, resolved_name, _resolved_type = resolved
        if expected_type == "custom" and resolved not in self._profile.custom_client_tools:
            return None
        return _StreamItemState(
            str(item_type),
            resolved_namespace,
            resolved_name,
            str(call_id),
        )

    def _capture_replay_candidate(
        self,
        *,
        item_id: str | None,
        state: _StreamItemState,
        encrypted_content: str | None = None,
    ) -> None:
        if state.item_type == "reasoning":
            if not self._profile.codex_encrypted_reasoning_replay or not state.encrypted_reasoning:
                return
            kind = "reasoning"
        elif state.item_type in {"function_call", "custom_tool_call"}:
            kind = state.item_type
            # Cipher is populated by the reasoning path only (id-bearing or
            # id-less validated done terminals); tool events never carry it.
            assert encrypted_content is None
        else:
            return
        self._replay_reference_candidates.append(
            CodexReplayStreamCandidate(
                item_kind=kind,
                item_id=item_id,
                call_id=state.call_id,
                tool_namespace=state.namespace,
                tool_name=state.name,
                encrypted_content=encrypted_content,
            )
        )

    def _resolve_declared_tool(
        self,
        namespace: Any,
        name: str,
        tool_type: str,
    ) -> tuple[str, str, str] | None:
        if isinstance(namespace, str):
            candidate = (namespace, name, tool_type)
            return candidate if candidate in self._profile.declared_client_tools else None
        matches = [
            declaration
            for declaration in self._profile.declared_client_tools
            if declaration[1] == name and declaration[2] == tool_type
        ]
        return matches[0] if len(matches) == 1 else None

    def _validate_tool_delta(self, payload: Mapping[str, Any], event_type: str) -> bool:
        allowed = {"type", "item_id", "output_index", "delta", "sequence_number"}
        if event_type == "response.custom_tool_call_input.delta":
            allowed.add("call_id")
        if not _only_fields(payload, allowed) or not _validate_delta_event(
            payload, require_item=not (
                self._profile.allow_sparse_function_events
                and event_type == "response.function_call_arguments.delta"
            )
        ):
            return False
        item_id = payload.get("item_id")
        if not isinstance(item_id, str):
            return False
        state = self._active_items.get(item_id)
        expected_item_type = (
            "function_call"
            if event_type == "response.function_call_arguments.delta"
            else "custom_tool_call"
        )
        if state is None or state.item_type != expected_item_type:
            return False
        if item_id in self._function_arguments_done:
            return False
        if self._profile.require_output_indices:
            # Required-index native profiles (both native pairs): the
            # position is REQUIRED and must equal the index registered by
            # the validated added event; a missing registration (map
            # absent) fails closed.  Any missing-position derivation
            # (repair flag, compat pair) already replaced the payload
            # index before this check.
            if (not _required_index(payload, "output_index")
                    or self._function_output_indices.get(item_id)
                    != payload["output_index"]):
                return False
        elif self._profile.allow_sparse_function_events:
            # Legacy sparse wire: an optional supplied index must still
            # equal the registered one when both are present.
            if ("output_index" in payload
                    and item_id in self._function_output_indices
                    and payload["output_index"] != self._function_output_indices[item_id]):
                return False
        call_id = payload.get("call_id")
        if call_id is not None and (
            not _bounded_identifier(call_id, required=True) or call_id != state.call_id
        ):
            return False
        delta = payload.get("delta")
        assert isinstance(delta, str)
        if len((state.delta_text + delta).encode("utf-8")) > _MAX_STREAM_CUMULATIVE_ITEM_BYTES:
            return False
        state.delta_text += delta
        return True

    def _validate_sparse_function_arguments_done(self, payload: Mapping[str, Any]) -> bool:
        allowed = {"type", "item_id", "output_index", "sequence_number", "name", "arguments"}
        if not _only_fields(payload, allowed):
            return False
        item_id = payload.get("item_id")
        arguments = payload.get("arguments")
        if (not _bounded_identifier(item_id, required=True)
                or not _optional_index(payload, "sequence_number")
                or not isinstance(arguments, str)
                or not _bounded_utf8(arguments, _MAX_STREAM_CUMULATIVE_ITEM_BYTES)):
            return False
        if self._profile.require_output_indices:
            # Required-index native profiles (both native pairs): the
            # position is REQUIRED and must equal the index registered by
            # the validated added event; an unregistered (orphan) item
            # fails closed.  Any missing-position derivation (repair
            # flag, compat pair) already replaced the payload index
            # before this check.
            if (not _required_index(payload, "output_index")
                    or self._function_output_indices.get(item_id)
                    != payload["output_index"]):
                return False
        elif not _optional_index(payload, "output_index"):
            return False
        state = self._active_items.get(item_id)
        if (state is None or state.item_type != "function_call"
                or item_id in self._function_arguments_done
                or arguments != state.delta_text):
            return False
        if "name" in payload and payload["name"] != state.name:
            return False
        if (not self._profile.require_output_indices
                and "output_index" in payload
                and item_id in self._function_output_indices
                and payload["output_index"] != self._function_output_indices[item_id]):
            return False
        self._function_arguments_done.add(item_id)
        return True

    def _validate_codex_function_event(self, payload: Mapping[str, Any], event_type: str) -> bool:
        """Validate the exact 0.149 function-call lifecycle, in sequence."""
        if self._strict_response_id is None or self._strict_response_completed:
            return False
        if event_type in {"response.output_item.added", "response.output_item.done"}:
            return self._validate_codex_function_output_item(payload, event_type)
        if event_type == "response.function_call_arguments.delta":
            allowed = {"type", "item_id", "output_index", "sequence_number", "delta"}
            if not _only_fields(payload, allowed):
                return False
            item_id = payload.get("item_id")
            if not _bounded_identifier(item_id, required=True) or not _required_index(
                payload, "output_index"
            ):
                return False
            assert isinstance(item_id, str)
            state = self._active_items.get(item_id)
            if (
                state is None
                or state.item_type != "function_call"
                or self._function_output_indices.get(item_id) != payload["output_index"]
                or item_id in self._function_arguments_done
                or item_id in self._function_output_done
            ):
                return False
            delta = payload.get("delta")
            if not isinstance(delta, str) or not _bounded_utf8(
                delta, _MAX_STREAM_DELTA_BYTES, nonempty=True
            ):
                return False
            if not _bounded_utf8(
                state.delta_text + delta, _MAX_STREAM_CUMULATIVE_ITEM_BYTES
            ) or not self._accept_strict_sequence(payload):
                return False
            state.delta_text += delta
            self._function_delta_seen.add(item_id)
            return True

        allowed = {
            "type",
            "item_id",
            "output_index",
            "sequence_number",
            "name",
            "arguments",
        }
        if not _only_fields(payload, allowed):
            return False
        item_id = payload.get("item_id")
        name = payload.get("name")
        arguments = payload.get("arguments")
        if (
            not _bounded_identifier(item_id, required=True)
            or not _required_index(payload, "output_index")
            or not isinstance(name, str)
            or not _bounded_utf8(name, 256, nonempty=True)
            or not isinstance(arguments, str)
            or not _bounded_utf8(arguments, _MAX_STREAM_ITEM_TEXT_BYTES)
        ):
            return False
        assert isinstance(item_id, str)
        state = self._active_items.get(item_id)
        if (
            state is None
            or state.item_type != "function_call"
            or self._function_output_indices.get(item_id) != payload["output_index"]
            or state.name != name
            or item_id in self._function_arguments_done
            or item_id in self._function_output_done
            or item_id not in self._function_delta_seen
            or arguments != state.delta_text
            or not self._accept_strict_sequence(payload)
        ):
            return False
        self._function_arguments_done.add(item_id)
        return True

    def _validate_codex_function_output_item(
        self, payload: Mapping[str, Any], event_type: str
    ) -> bool:
        if not _only_fields(payload, {"type", "output_index", "sequence_number", "item"}):
            return False
        if not _required_index(payload, "output_index") or not _required_index(
            payload, "sequence_number"
        ):
            return False
        item = payload.get("item")
        base_fields = {
            "type",
            "id",
            "status",
            "namespace",
            "name",
            "arguments",
            "call_id",
        }
        added_fields = (base_fields, base_fields | {"caller"})
        # vLLM/OpenAI 0.149 serializes the event coordinates at the event
        # level only.  Inner coordinates are not part of the reviewed done
        # item contract and must be rejected as smuggled fields.
        done_fields = (base_fields, base_fields | {"caller"})
        allowed_fields = added_fields if event_type == "response.output_item.added" else done_fields
        if not isinstance(item, Mapping) or set(item) not in allowed_fields:
            return False
        item_id = item.get("id")
        call_id = item.get("call_id")
        name = item.get("name")
        if (
            not _bounded_identifier(item_id, required=True)
            or not _bounded_identifier(call_id, required=True)
            or not isinstance(name, str)
            or not _bounded_utf8(name, 256, nonempty=True)
            or item.get("type") != "function_call"
            or item.get("namespace") is not None
            or item.get("caller") is not None
            or not isinstance(item.get("arguments"), str)
            or not _bounded_utf8(item["arguments"], _MAX_STREAM_ITEM_TEXT_BYTES)
            or not self._accept_strict_sequence(payload)
        ):
            return False
        assert isinstance(item_id, str)
        assert isinstance(call_id, str)
        assert isinstance(name, str)
        output_index = int(payload["output_index"])
        if event_type == "response.output_item.added":
            if (
                item.get("status") != "in_progress"
                or item.get("arguments") != ""
                or item_id in self._seen_item_ids
                or call_id in self._seen_call_ids
                or bool(self._function_output_indices)
                or self._codex_output_items_started >= MAX_CODEX_TYPED_RESPONSE_OUTPUT_ITEMS
                or self._resolve_declared_tool(None, name, "function") is None
            ):
                return False
            self._seen_item_ids.add(item_id)
            self._seen_call_ids.add(call_id)
            self._function_output_indices[item_id] = output_index
            self._active_items[item_id] = _StreamItemState(
                "function_call", "functions", name, call_id
            )
            self._codex_output_items_started += 1
            return True

        state = self._active_items.get(item_id)
        if (
            item.get("status") != "completed"
            or state is None
            or state.item_type != "function_call"
            or self._function_output_indices.get(item_id) != output_index
            or state.call_id != call_id
            or state.name != name
            or item_id in self._function_output_done
        ):
            return False
        arguments = item.get("arguments")
        zero_argument_omission = (
            name in self._profile.zero_argument_function_names
            and item_id not in self._function_delta_seen
            and item_id not in self._function_arguments_done
            and arguments == ""
        )
        ordinary_completion = (
            item_id in self._function_arguments_done and arguments == state.delta_text
        )
        if not zero_argument_omission and not ordinary_completion:
            return False
        self._function_output_done.add(item_id)
        self._function_done_states[item_id] = state
        del self._active_items[item_id]
        self._capture_replay_candidate(item_id=item_id, state=state)
        return True

    def _validate_reasoning_event(
        self,
        payload: Mapping[str, Any],
        event_type: str,
        *,
        strict_codex: bool = False,
    ) -> bool:
        common = {"type", "item_id", "output_index", "sequence_number"}
        if event_type == "response.reasoning_summary_part.added":
            allowed = common | {"summary_index", "part"}
        elif event_type == "response.reasoning_summary_text.done":
            allowed = common | {"summary_index", "text"}
        elif event_type == "response.reasoning_summary_text.delta":
            allowed = common | {"summary_index", "delta"}
        elif event_type == "response.reasoning_summary_part.done":
            allowed = common | {"summary_index", "part"}
        elif event_type == "response.reasoning_text.done":
            allowed = common | {"content_index", "text"}
        else:
            allowed = common | {"content_index", "delta"}
        if not _only_fields(payload, allowed):
            return False
        item_id = payload.get("item_id")
        if not _bounded_identifier(item_id, required=True):
            return False
        sparse_visible = (
            self._profile.allow_sparse_visible_reasoning
            and not strict_codex
            and event_type in {"response.reasoning_text.delta", "response.reasoning_text.done"}
        )
        if "output_index" in payload or not sparse_visible:
            if not _required_index(payload, "output_index"):
                return False
        if strict_codex:
            if not self._accept_strict_sequence(payload):
                return False
        elif not _optional_index(payload, "sequence_number"):
            return False
        state = self._active_items.get(str(item_id))
        if state is None or state.item_type != "reasoning":
            return False
        if strict_codex and int(payload["output_index"]) != self._reasoning_output_indices.get(
            str(item_id)
        ):
            return False

        if event_type == "response.reasoning_summary_part.added":
            if not _required_index(payload, "summary_index"):
                return False
            part = payload.get("part")
            if not isinstance(part, Mapping) or not _validate_reasoning_text_part(
                part, expected_type="summary_text"
            ):
                return False
            return True

        if (
            not strict_codex
            and event_type == "response.reasoning_summary_part.done"
            and self._profile.allow_reasoning_summary_part_done
        ):
            # Summary-part closure for the selected OpenCode native profile
            # stream: the delivered part text must equal the accumulated
            # deltas.  The strict 0.149 dialect and every other profile
            # reject this event type as before.
            if not _required_index(payload, "summary_index"):
                return False
            part = payload.get("part")
            if not isinstance(part, Mapping) or not _validate_reasoning_text_part(
                part, expected_type="summary_text"
            ):
                return False
            accumulated = self._reasoning_deltas.get(
                (str(item_id), "summary", int(payload["summary_index"]))
            )
            if accumulated is not None and part.get("text") != accumulated:
                return False
            return True

        is_content = event_type in ("response.reasoning_text.delta", "response.reasoning_text.done")
        if strict_codex and (not is_content or int(payload["content_index"]) != 0):
            return False
        index_name = "content_index" if is_content else "summary_index"
        if not _required_index(payload, index_name):
            return False
        index = int(payload[index_name])
        category = "content" if is_content else "summary"
        key = (str(item_id), category, index)
        field = (
            "text"
            if event_type
            in ("response.reasoning_summary_text.done", "response.reasoning_text.done")
            else "delta"
        )
        value = payload.get(field)
        limit = _MAX_STREAM_ITEM_TEXT_BYTES if field == "text" else _MAX_STREAM_DELTA_BYTES
        if not isinstance(value, str) or not _bounded_utf8(value, limit):
            return False
        if field == "text":
            prior = self._reasoning_deltas.get(key)
            if strict_codex:
                strict_key = (str(item_id), int(payload["content_index"]))
                if (
                    strict_key not in self._reasoning_parts_added
                    or strict_key not in self._reasoning_delta_seen
                    or strict_key in self._reasoning_text_done
                    or strict_key in self._reasoning_parts_done
                    or value != (prior or "")
                ):
                    return False
                self._reasoning_text_done.add(strict_key)
                return True
            return prior is None or prior == value
        if strict_codex:
            strict_key = (str(item_id), int(payload["content_index"]))
            if (
                strict_key not in self._reasoning_parts_added
                or strict_key in self._reasoning_text_done
                or strict_key in self._reasoning_parts_done
            ):
                return False
        combined = self._reasoning_deltas.get(key, "") + value
        if len(combined.encode("utf-8")) > _MAX_STREAM_CUMULATIVE_ITEM_BYTES:
            return False
        self._reasoning_deltas[key] = combined
        if strict_codex:
            self._reasoning_delta_seen.add((str(item_id), int(payload["content_index"])))
        return True

    def _validate_codex_reasoning_output_item(
        self, payload: Mapping[str, Any], event_type: str
    ) -> bool:
        """Validate the exact vLLM/OpenAI reasoning-item state transition."""
        if not _only_fields(payload, {"type", "output_index", "item", "sequence_number"}):
            return False
        if not _required_index(payload, "output_index") or not _required_index(
            payload, "sequence_number"
        ):
            return False
        item = payload.get("item")
        if not isinstance(item, Mapping):
            return False
        if set(item) != {"type", "id", "summary", "content", "encrypted_content", "status"}:
            return False
        item_id = item.get("id")
        if not _bounded_identifier(item_id, required=True):
            return False
        assert isinstance(item_id, str)
        output_index = int(payload["output_index"])
        if item.get("type") != "reasoning" or item.get("summary") != []:
            return False
        if item.get("encrypted_content") is not None:
            return False
        if not self._accept_strict_sequence(payload):
            return False

        if event_type == "response.output_item.added":
            if item.get("status") != "in_progress" or item.get("content") is not None:
                return False
            if (
                item_id in self._seen_item_ids
                or item_id in self._reasoning_output_indices
                or self._codex_output_items_started >= MAX_CODEX_TYPED_RESPONSE_OUTPUT_ITEMS
            ):
                return False
            self._seen_item_ids.add(item_id)
            self._reasoning_output_indices[item_id] = output_index
            self._active_items[item_id] = _StreamItemState("reasoning", None, None, None)
            self._codex_output_items_started += 1
            return True

        if item.get("status") != "completed" or item_id in self._reasoning_output_done:
            return False
        if self._reasoning_output_indices.get(item_id) != output_index:
            return False
        key = (item_id, 0)
        if key not in self._reasoning_parts_done:
            return False
        if item_id not in self._active_items:
            return False
        reasoning_text = self._reasoning_deltas.get((item_id, "content", 0), "")
        if item.get("content") != [{"type": "reasoning_text", "text": reasoning_text}]:
            return False
        del self._active_items[item_id]
        self._reasoning_output_done.add(item_id)
        return True

    def _validate_codex_message_output_item(
        self, payload: Mapping[str, Any], event_type: str
    ) -> bool:
        if not _only_fields(payload, {"type", "output_index", "item", "sequence_number"}):
            return False
        if not _required_index(payload, "output_index") or not _required_index(
            payload, "sequence_number"
        ):
            return False
        item = payload.get("item")
        expected_item_fields = {"type", "id", "status", "role", "content", "phase"}
        if event_type == "response.output_item.done":
            expected_item_fields.add("summary")
        if not isinstance(item, Mapping) or set(item) != expected_item_fields:
            return False
        item_id = item.get("id")
        if not _bounded_identifier(item_id, required=True):
            return False
        assert isinstance(item_id, str)
        output_index = int(payload["output_index"])
        if (
            item.get("type") != "message"
            or item.get("role") != "assistant"
            or item.get("phase") is not None
        ):
            return False
        if not self._accept_strict_sequence(payload):
            return False

        if event_type == "response.output_item.added":
            if item.get("status") != "in_progress" or item.get("content") != []:
                return False
            if (
                item_id in self._seen_item_ids
                or item_id in self._message_output_indices
                or self._codex_output_items_started >= MAX_CODEX_TYPED_RESPONSE_OUTPUT_ITEMS
            ):
                return False
            self._seen_item_ids.add(item_id)
            self._message_output_indices[item_id] = output_index
            self._active_items[item_id] = _StreamItemState("message", None, None, None)
            self._codex_output_items_started += 1
            return True

        if (
            item.get("status") != "completed"
            or item.get("summary") != []
            or item_id in self._message_output_done
        ):
            return False
        if self._message_output_indices.get(item_id) != output_index:
            return False
        if item_id not in self._active_items:
            return False
        key = (item_id, 0)
        if key not in self._message_parts_done:
            return False
        text = self._message_text_deltas.get(key, "")
        if item.get("content") != [
            {
                "type": "output_text",
                "text": text,
                "annotations": [],
                "logprobs": None,
            }
        ]:
            return False
        del self._active_items[item_id]
        self._message_output_done.add(item_id)
        return True

    def _validate_codex_message_content_part(
        self, payload: Mapping[str, Any], event_type: str
    ) -> bool:
        if not _only_fields(
            payload,
            {"type", "item_id", "output_index", "content_index", "part", "sequence_number"},
        ):
            return False
        item_id = payload.get("item_id")
        if not _bounded_identifier(item_id, required=True):
            return False
        if (
            not _required_index(payload, "output_index")
            or not _required_index(payload, "content_index")
            or not _required_index(payload, "sequence_number")
        ):
            return False
        assert isinstance(item_id, str)
        state = self._active_items.get(item_id)
        if state is None or state.item_type != "message":
            return False
        output_index = int(payload["output_index"])
        content_index = int(payload["content_index"])
        if self._message_output_indices.get(item_id) != output_index or content_index != 0:
            return False
        part = payload.get("part")
        expected_logprobs = [] if event_type == "response.content_part.added" else None
        if not _validate_codex_output_text_part(part, logprobs=expected_logprobs):
            return False
        if not self._accept_strict_sequence(payload):
            return False
        key = (item_id, content_index)
        if event_type == "response.content_part.added":
            if key in self._message_parts_added or key in self._message_parts_done:
                return False
            if part["text"] != "":
                return False
            self._message_parts_added.add(key)
            return True
        if key not in self._message_parts_added or key in self._message_parts_done:
            return False
        if key not in self._message_text_done:
            return False
        if part["text"] != self._message_text_deltas.get(key, ""):
            return False
        self._message_parts_done.add(key)
        return True

    def _validate_codex_message_text_event(
        self, payload: Mapping[str, Any], event_type: str
    ) -> bool:
        common = {"type", "item_id", "output_index", "content_index", "sequence_number", "logprobs"}
        allowed = common | ({"delta"} if event_type == "response.output_text.delta" else {"text"})
        if not _only_fields(payload, allowed):
            return False
        item_id = payload.get("item_id")
        if not _bounded_identifier(item_id, required=True):
            return False
        if (
            not _required_index(payload, "output_index")
            or not _required_index(payload, "content_index")
            or not _required_index(payload, "sequence_number")
        ):
            return False
        if payload.get("logprobs") != []:
            return False
        assert isinstance(item_id, str)
        state = self._active_items.get(item_id)
        if state is None or state.item_type != "message":
            return False
        if self._message_output_indices.get(item_id) != int(payload["output_index"]):
            return False
        if int(payload["content_index"]) != 0 or not self._accept_strict_sequence(payload):
            return False
        key = (item_id, 0)
        if key not in self._message_parts_added:
            return False
        if event_type == "response.output_text.delta":
            if key in self._message_text_done or key in self._message_parts_done:
                return False
            delta = payload.get("delta")
            if not isinstance(delta, str) or not _bounded_utf8(delta, _MAX_STREAM_DELTA_BYTES):
                return False
            combined = self._message_text_deltas.get(key, "") + delta
            if not _bounded_utf8(combined, _MAX_STREAM_CUMULATIVE_ITEM_BYTES):
                return False
            self._message_text_deltas[key] = combined
            self._message_delta_seen.add(key)
            return True
        if key in self._message_text_done or key in self._message_parts_done:
            return False
        text = payload.get("text")
        if (
            not isinstance(text, str)
            or not _bounded_utf8(text, _MAX_STREAM_ITEM_TEXT_BYTES)
            or key not in self._message_delta_seen
            or text != self._message_text_deltas.get(key, "")
        ):
            return False
        self._message_text_done.add(key)
        return True

    def _validate_codex_response_event(self, payload: Mapping[str, Any], event_type: str) -> bool:
        if not _only_fields(payload, {"type", "response", "sequence_number"}):
            return False
        if event_type in {"response.created", "response.in_progress"}:
            if not _validate_response_progress_event(payload) or not _required_index(
                payload, "sequence_number"
            ):
                return False
            response = payload["response"]
            assert isinstance(response, Mapping)
            if not _validate_codex_response_envelope(response):
                return False
            if ("output" in response and response["output"] != []) or (
                "usage" in response and response["usage"] is not None
            ):
                return False
            response_id = response.get("id")
            if event_type == "response.created":
                if self._strict_response_id is not None or response.get("status") not in {
                    "queued",
                    "in_progress",
                }:
                    return False
                self._strict_response_id = response_id
            elif self._strict_response_id != response_id or response.get("status") != "in_progress":
                return False
            return self._accept_strict_sequence(payload)

        if not _validate_response_completed_event(payload) or not _required_index(
            payload, "sequence_number"
        ):
            return False
        response = payload["response"]
        assert isinstance(response, Mapping)
        if (
            self._strict_response_id is None
            or response.get("id") != self._strict_response_id
            or response.get("status") != "completed"
            or self._strict_response_completed
            or self._active_items
            or not (
                self._reasoning_output_done
                or self._message_output_done
                or self._function_output_done
            )
        ):
            return False
        if not _validate_codex_response_envelope(response):
            return False
        usage = response.get("usage")
        if (
            not isinstance(usage, Mapping)
            or not _validate_completed_usage(usage, strict_vllm_responses=True)
            or not _validate_codex_completed_output(
                response.get("output"),
                allow_function_calls=self._profile.codex_0149_function_tool_events,
                function_states=self._function_done_states,
            )
        ):
            return False
        if not self._accept_strict_sequence(payload):
            return False
        self._strict_response_completed = True
        return True

    def _accept_strict_sequence(self, payload: Mapping[str, Any]) -> bool:
        sequence = payload.get("sequence_number")
        if not _required_index(payload, "sequence_number"):
            return False
        assert isinstance(sequence, int)
        if self._strict_last_sequence is not None and sequence <= self._strict_last_sequence:
            return False
        self._strict_last_sequence = sequence
        return True

    def _validate_reasoning_part_event(self, payload: Mapping[str, Any], event_type: str) -> bool:
        if not _only_fields(
            payload,
            {"type", "item_id", "output_index", "content_index", "part", "sequence_number"},
        ):
            return False
        item_id = payload.get("item_id")
        if not _bounded_identifier(item_id, required=True):
            return False
        if (
            not _required_index(payload, "output_index")
            or not _required_index(payload, "content_index")
            or not self._accept_strict_sequence(payload)
        ):
            return False
        state = self._active_items.get(str(item_id))
        if state is None or state.item_type != "reasoning":
            return False
        output_index = int(payload["output_index"])
        content_index = int(payload["content_index"])
        if output_index != self._reasoning_output_indices.get(str(item_id)) or content_index != 0:
            return False
        key = (str(item_id), content_index)
        part = payload.get("part")
        if not isinstance(part, Mapping) or not _validate_reasoning_text_part(
            part, expected_type="reasoning_text"
        ):
            return False
        if event_type == "response.reasoning_part.added":
            if key in self._reasoning_parts_added or key in self._reasoning_parts_done:
                return False
            if part.get("text") != "":
                return False
            self._reasoning_parts_added.add(key)
            return True
        if key not in self._reasoning_parts_added or key in self._reasoning_parts_done:
            return False
        if key not in self._reasoning_text_done:
            return False
        expected = self._reasoning_deltas.get((str(item_id), "content", content_index), "")
        if part.get("text") != expected:
            return False
        self._reasoning_parts_done.add(key)
        return True


def _only_fields(value: Mapping[str, Any], allowed: set[str]) -> bool:
    return not (set(value) - allowed)


def _tool_item_fingerprint(item: Mapping[str, Any]) -> str:
    """Transient equality commitment; no arguments/results in evidence or storage."""
    semantic = [item.get(key) for key in (
        "type", "namespace", "name", "call_id", "arguments", "input",
    )]
    return hashlib.sha256(json.dumps(semantic, ensure_ascii=True).encode("ascii")).hexdigest()


def _bounded_utf8(value: str, max_bytes: int, *, nonempty: bool = False) -> bool:
    if nonempty and not value:
        return False
    try:
        return len(value.encode("utf-8")) <= max_bytes
    except UnicodeError:
        return False


def _bounded_identifier(value: Any, *, required: bool) -> bool:
    if value is None:
        return not required
    return isinstance(value, str) and _IDENTIFIER_RE.fullmatch(value) is not None


def _optional_index(value: Mapping[str, Any], name: str) -> bool:
    if name not in value:
        return True
    return _valid_index(value.get(name))


def _required_index(value: Mapping[str, Any], name: str) -> bool:
    return name in value and _valid_index(value.get(name))


def _valid_index(value: Any) -> bool:
    return (
        not isinstance(value, bool) and isinstance(value, int) and 0 <= value <= _MAX_STREAM_INDEX
    )


def _optional_item_status(item: Mapping[str, Any]) -> bool:
    status = item.get("status")
    return status is None or status in _ITEM_STATUSES


def _validate_response_progress_event(payload: Mapping[str, Any]) -> bool:
    if not _only_fields(payload, {"type", "response", "sequence_number"}):
        return False
    if not _optional_index(payload, "sequence_number"):
        return False
    response = payload.get("response")
    if not isinstance(response, Mapping):
        return False
    if "id" not in response:
        return False
    if not _bounded_identifier(response.get("id"), required=True):
        return False
    object_type = response.get("object")
    if object_type is not None and object_type != "response":
        return False
    status = response.get("status")
    if status is not None and status not in {"queued", "in_progress"}:
        return False
    created_at = response.get("created_at")
    if created_at is not None and (
        isinstance(created_at, bool) or not isinstance(created_at, int) or created_at < 0
    ):
        return False
    model = response.get("model")
    return model is None or (isinstance(model, str) and _bounded_utf8(model, 256, nonempty=True))


def _validate_response_completed_event(payload: Mapping[str, Any]) -> bool:
    response = payload.get("response")
    if not isinstance(response, Mapping):
        return False
    if "id" not in response:
        return False
    status = response.get("status")
    return status is None or status in {"completed", "incomplete"}


def _validate_completed_usage(
    usage: Mapping[str, Any], *, strict_vllm_responses: bool = False
) -> bool:
    if not _only_fields(
        usage,
        {
            "input_tokens",
            "input_tokens_details",
            "output_tokens",
            "output_tokens_details",
            "total_tokens",
        },
    ):
        return False
    for name in ("input_tokens", "output_tokens", "total_tokens"):
        value = usage.get(name)
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= _MAX_STREAM_TOKEN_COUNT
        ):
            return False
    input_details = usage.get("input_tokens_details")
    if strict_vllm_responses:
        if not isinstance(input_details, Mapping) or set(input_details) != {
            "cached_tokens",
            "input_tokens_per_turn",
            "cached_tokens_per_turn",
        }:
            return False
        if not _validate_nonnegative_count(input_details.get("cached_tokens")):
            return False
        if not _validate_per_turn_counts(input_details.get("input_tokens_per_turn")):
            return False
        if not _validate_per_turn_counts(input_details.get("cached_tokens_per_turn")):
            return False
        if len(input_details["input_tokens_per_turn"]) != len(
            input_details["cached_tokens_per_turn"]
        ):
            return False
    elif input_details is not None and not isinstance(input_details, Mapping):
        return False
    output_details = usage.get("output_tokens_details")
    if strict_vllm_responses:
        if not isinstance(output_details, Mapping) or set(output_details) != {
            "reasoning_tokens",
            "tool_output_tokens",
            "output_tokens_per_turn",
            "tool_output_tokens_per_turn",
        }:
            return False
        if not _validate_nonnegative_count(output_details.get("reasoning_tokens")):
            return False
        if not _validate_nonnegative_count(output_details.get("tool_output_tokens")):
            return False
        if not _validate_per_turn_counts(output_details.get("output_tokens_per_turn")):
            return False
        if not _validate_per_turn_counts(output_details.get("tool_output_tokens_per_turn")):
            return False
        if len(output_details["output_tokens_per_turn"]) != len(
            output_details["tool_output_tokens_per_turn"]
        ):
            return False
        return usage["input_tokens"] + usage["output_tokens"] == usage["total_tokens"]
    if output_details is not None and not isinstance(output_details, Mapping):
        return False
    if output_details is not None and "reasoning_tokens" in output_details:
        reasoning_tokens = output_details.get("reasoning_tokens")
        if (
            isinstance(reasoning_tokens, bool)
            or not isinstance(reasoning_tokens, int)
            or not 0 <= reasoning_tokens <= _MAX_STREAM_TOKEN_COUNT
        ):
            return False
    return True


def _validate_codex_response_envelope(response: Mapping[str, Any]) -> bool:
    """Bound optional vLLM/OpenAI response-envelope echoes before retention."""

    if set(response) - _CODEX_RESPONSE_ENVELOPE_FIELDS:
        return False
    if any(
        response.get(field) is not None
        for field in (
            "input_messages",
            "output_messages",
            "kv_transfer_params",
            "ec_transfer_params",
        )
    ):
        return False
    envelope = {key: value for key, value in response.items() if key not in {"output", "usage"}}
    try:
        encoded = json.dumps(
            envelope,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("ascii")
    except (TypeError, ValueError, UnicodeError):
        return False
    return len(encoded) <= _MAX_CODEX_RESPONSE_ENVELOPE_BYTES


def _validate_nonnegative_count(value: Any) -> bool:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= _MAX_STREAM_TOKEN_COUNT
    )


def _validate_per_turn_counts(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= _MAX_STREAM_CONTENT_PARTS
        and all(_validate_nonnegative_count(count) for count in value)
    )


def _validate_codex_completed_output(
    output: Any,
    *,
    allow_function_calls: bool = False,
    function_states: Mapping[str, _StreamItemState] | None = None,
) -> bool:
    if (
        not isinstance(output, list)
        or not output
        or len(output) > MAX_CODEX_TYPED_RESPONSE_OUTPUT_ITEMS
    ):
        return False
    total_bytes = 0
    for item in output:
        if not _validate_codex_completed_output_item(
            item,
            allow_function_call=allow_function_calls,
            function_states=function_states,
        ):
            return False
        total_bytes += _codex_completed_output_item_bytes(item)
        if total_bytes > MAX_CODEX_TYPED_RESPONSE_OUTPUT_BYTES:
            return False
    return True


def _codex_completed_output_item_bytes(item: Any) -> int:
    if not isinstance(item, Mapping):
        return 0
    item_type = item.get("type")
    if item_type == "function_call":
        arguments = item.get("arguments")
        return len(arguments.encode("utf-8")) if isinstance(arguments, str) else 0
    if item_type in {"reasoning", "message"}:
        total = 0
        if item_type == "reasoning":
            parts = item.get("summary")
            if isinstance(parts, list):
                total += sum(
                    len(part["text"].encode("utf-8"))
                    for part in parts
                    if isinstance(part, Mapping) and isinstance(part.get("text"), str)
                )
        parts = item.get("content")
        if isinstance(parts, list):
            total += sum(
                len(part["text"].encode("utf-8"))
                for part in parts
                if isinstance(part, Mapping) and isinstance(part.get("text"), str)
            )
        return total
    return 0


def _validate_codex_completed_output_item(
    item: Any,
    *,
    allow_function_call: bool = False,
    function_states: Mapping[str, _StreamItemState] | None = None,
) -> bool:
    if not isinstance(item, Mapping):
        return False
    item_type = item.get("type")
    if not _bounded_identifier(item.get("id"), required=True):
        return False
    if item_type == "reasoning":
        if set(item) != {"type", "id", "summary", "content", "encrypted_content", "status"}:
            return False
        if (
            item.get("status") is not None
            or item.get("summary") != []
            or item.get("encrypted_content") is not None
        ):
            return False
        content = item.get("content")
        if not isinstance(content, list) or len(content) > _MAX_STREAM_CONTENT_PARTS:
            return False
        return all(
            isinstance(part, Mapping)
            and set(part) == {"type", "text"}
            and part.get("type") == "reasoning_text"
            and isinstance(part.get("text"), str)
            and _bounded_utf8(part["text"], _MAX_STREAM_ITEM_TEXT_BYTES)
            for part in content
        )
    if item_type == "function_call":
        if not allow_function_call or function_states is None:
            return False
        function_fields = {
            "type",
            "id",
            "status",
            "namespace",
            "name",
            "arguments",
            "call_id",
            "caller",
        }
        if set(item) not in (function_fields, function_fields - {"caller"}):
            return False
        if (
            item.get("status") != "completed"
            or item.get("namespace") is not None
            or item.get("caller") is not None
            or not isinstance(item.get("name"), str)
            or not _bounded_utf8(item["name"], 256, nonempty=True)
            or not isinstance(item.get("call_id"), str)
            or not _bounded_identifier(item.get("call_id"), required=True)
            or not isinstance(item.get("arguments"), str)
            or not _bounded_utf8(item["arguments"], _MAX_STREAM_ITEM_TEXT_BYTES)
        ):
            return False
        if len(function_states) != 1:
            return False
        state = next(iter(function_states.values()))
        return state.name == item.get("name") and state.delta_text == item.get("arguments")
    if item_type != "message" or set(item) != {"type", "id", "status", "role", "content", "phase"}:
        return False
    if (
        item.get("status") != "completed"
        or item.get("role") != "assistant"
        or item.get("phase") is not None
    ):
        return False
    content = item.get("content")
    return (
        isinstance(content, list)
        and bool(content)
        and len(content) <= _MAX_STREAM_CONTENT_PARTS
        and all(_validate_codex_output_text_part(part, logprobs=None) for part in content)
    )


def _validate_delta_event(payload: Mapping[str, Any], *, require_item: bool) -> bool:
    allowed = {
        "type",
        "item_id",
        "output_index",
        "content_index",
        "delta",
        "sequence_number",
        "logprobs",
        "obfuscation",
    }
    if payload.get("type") == "response.custom_tool_call_input.delta":
        allowed.add("call_id")
    if not _only_fields(payload, allowed):
        return False
    delta = payload.get("delta")
    if not isinstance(delta, str) or not _bounded_utf8(delta, _MAX_STREAM_DELTA_BYTES):
        return False
    if not _optional_index(payload, "sequence_number"):
        return False
    if require_item:
        return _bounded_identifier(payload.get("item_id"), required=True) and _required_index(
            payload, "output_index"
        )
    if not _bounded_identifier(payload.get("item_id"), required=False):
        return False
    return _optional_index(payload, "output_index") and _optional_index(payload, "content_index")


def _validate_assistant_message_item(item: Mapping[str, Any]) -> bool:
    if not _only_fields(
        item, {"type", "id", "status", "role", "content", "phase", "summary", "annotations"}
    ):
        return False
    if item.get("role") != "assistant" or not _optional_item_status(item):
        return False
    phase = item.get("phase")
    if phase is not None and phase not in _MESSAGE_PHASES:
        return False
    content = item.get("content")
    if not isinstance(content, list) or len(content) > _MAX_STREAM_CONTENT_PARTS:
        return False
    total_bytes = 0
    for part in content:
        if not isinstance(part, Mapping) or not _only_fields(
            part, {"type", "text", "annotations", "logprobs"}
        ):
            return False
        if part.get("type") != "output_text":
            return False
        text = part.get("text")
        if not isinstance(text, str) or not _bounded_utf8(text, _MAX_STREAM_ITEM_TEXT_BYTES):
            return False
        total_bytes += len(text.encode("utf-8"))
    return total_bytes <= _MAX_STREAM_ITEM_TEXT_BYTES


def _validate_reasoning_text_part(part: Mapping[str, Any], *, expected_type: str) -> bool:
    if not _only_fields(part, {"type", "text"}) or part.get("type") != expected_type:
        return False
    text = part.get("text")
    return isinstance(text, str) and _bounded_utf8(text, _MAX_STREAM_ITEM_TEXT_BYTES)


def _validate_codex_output_text_part(part: Any, *, logprobs: Any) -> bool:
    if not isinstance(part, Mapping) or set(part) != {"type", "text", "annotations", "logprobs"}:
        return False
    return (
        part.get("type") == "output_text"
        and isinstance(part.get("text"), str)
        and _bounded_utf8(part["text"], _MAX_STREAM_ITEM_TEXT_BYTES)
        and part.get("annotations") == []
        and part.get("logprobs") == logprobs
    )


def _validate_reasoning_item(
    item: Mapping[str, Any],
    *,
    event_type: str,
    encrypted_replay: bool,
    allow_visible_reasoning: bool = False,
    allow_idless: bool = False,
    allow_empty_visible: bool = False,
) -> int | None:
    if (
        allow_visible_reasoning
        and encrypted_replay
        and event_type == "response.output_item.done"
        and item.get("encrypted_content") in (None, "")
    ):
        required = {"type", "id", "summary"}
        if not allow_empty_visible:
            # Legacy visible done requires the content key; the captured
            # selected-native done carries only type/id/summary.
            required = required | {"content"}
        if not required.issubset(item) or not _only_fields(
            item, required | {"content", "status", "encrypted_content"}
        ):
            return None
        if "status" in item and item["status"] != "completed":
            return None
        # Missing/null/empty ciphertext all mean visible text, including when
        # other history enabled opaque replay. Keep the profile gate, content
        # bounds and lifecycle checks; this item creates no replay authority.
        return _validate_reasoning_item(item, event_type=event_type, encrypted_replay=False)
    if encrypted_replay:
        if event_type == "response.output_item.done":
            if set(item) == {"type", "id", "summary", "encrypted_content"}:
                # Present ID: exact-set shape plus bounded identifier, so a
                # null or malformed ID is still denied.
                if not _bounded_identifier(item.get("id"), required=True):
                    return None
            else:
                return None
            encrypted_content = item.get("encrypted_content")
            if not isinstance(encrypted_content, str) or not _bounded_utf8(
                encrypted_content,
                _MAX_STREAM_ENCRYPTED_REASONING_ITEM_BYTES,
                nonempty=True,
            ):
                return None
            encrypted_bytes = len(encrypted_content.encode("utf-8"))
        else:
            if not _only_fields(
                item, {"type", "id", "status", "summary", "content", "encrypted_content"}
            ):
                return None
            if not _optional_item_status(item):
                return None
            encrypted_value = item.get("encrypted_content")
            if encrypted_value in (None, ""):
                encrypted_bytes = 0
            elif not allow_idless:
                # Only the qualified OpenCode selected-profile stream emits
                # the ciphertext on the reasoning added item; every other
                # encrypted-replay profile keeps added items ciphertext-free.
                return None
            elif not isinstance(encrypted_value, str) or not _bounded_utf8(
                encrypted_value,
                _MAX_STREAM_ENCRYPTED_REASONING_ITEM_BYTES,
                nonempty=True,
            ):
                return None
            elif set(item) != {"type", "id", "encrypted_content"} or not _bounded_identifier(
                item.get("id"), required=True
            ):
                # The observed OpenCode added item carries exactly type/id/
                # encrypted_content -- no summary, status, or content.  Only
                # that bounded exact shape is a qualified added item; every
                # other combination fails closed on this profile.
                return None
            else:
                # Exact observed shape: the shared summary/content lifecycle
                # tail carries neither field by construction, so it is not
                # applied; the ciphertext bytes are already bounded above.
                return len(encrypted_value.encode("utf-8"))
    else:
        if not _only_fields(
            item, {"type", "id", "status", "summary", "content", "encrypted_content"}
        ):
            return None
        if not _optional_item_status(item):
            return None
        encrypted_value = item.get("encrypted_content")
        if encrypted_value not in (None, ""):
            return None
        encrypted_bytes = 0
    if "summary" not in item:
        # The captured native added item omits the summary key entirely and
        # the selected profile treats the omission as an empty list. An
        # explicit null summary is malformed and stays denied; legacy
        # profiles and done events keep the key required.
        if not (allow_empty_visible and event_type == "response.output_item.added"):
            return None
        summary = []
    else:
        summary = item["summary"]
    if not isinstance(summary, list) or len(summary) > _MAX_STREAM_CONTENT_PARTS:
        return None
    total_bytes = 0
    for part in summary:
        if not isinstance(part, Mapping) or not _validate_reasoning_text_part(
            part, expected_type="summary_text"
        ):
            return None
        total_bytes += len(str(part["text"]).encode("utf-8"))
    content = item.get("content")
    if content is not None:
        if not isinstance(content, list) or len(content) > _MAX_STREAM_CONTENT_PARTS:
            return None
        for part in content:
            if not isinstance(part, Mapping) or not _validate_reasoning_text_part(
                part, expected_type="reasoning_text"
            ):
                return None
            total_bytes += len(str(part["text"]).encode("utf-8"))
    if total_bytes > _MAX_STREAM_ITEM_TEXT_BYTES:
        return None
    return encrypted_bytes


def _same_stream_item(first: _StreamItemState, second: _StreamItemState) -> bool:
    return (
        first.item_type,
        first.namespace,
        first.name,
        first.call_id,
    ) == (
        second.item_type,
        second.namespace,
        second.name,
        second.call_id,
    )


def _event_generated_bytes(payload: Mapping[str, Any]) -> int:
    """Count generated string bytes without retaining or returning any content."""
    total = 0
    for field in ("delta", "text"):
        value = payload.get(field)
        if isinstance(value, str):
            total += len(value.encode("utf-8"))
    item = payload.get("item")
    if not isinstance(item, Mapping):
        return total
    for field in ("arguments", "input"):
        value = item.get(field)
        if isinstance(value, str):
            total += len(value.encode("utf-8"))
    encrypted_content = item.get("encrypted_content")
    if isinstance(encrypted_content, str):
        total += len(encrypted_content.encode("utf-8"))
    for field in ("content", "summary"):
        parts = item.get(field)
        if isinstance(parts, list):
            for part in parts:
                if isinstance(part, Mapping) and isinstance(part.get("text"), str):
                    total += len(part["text"].encode("utf-8"))
    return total


@dataclass(frozen=True, slots=True)
class ParsedSSEEvent:
    """Parsed SSE event data from an upstream provider."""

    data: str
    raw_event: str
    json_body: Mapping[str, Any] | None
    is_done: bool


def parse_sse_lines(lines: Iterable[str]) -> list[ParsedSSEEvent]:
    """Parse complete SSE events from line strings.

    This helper is intentionally small and does not log or persist event data.
    """
    events: list[ParsedSSEEvent] = []
    data_lines: list[str] = []

    for raw_line in lines:
        line = raw_line.rstrip("\r")
        if line == "":
            if data_lines:
                events.append(_event_from_data_lines(data_lines))
                data_lines = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("data:"):
            value = line[5:]
            if value.startswith(" "):
                value = value[1:]
            data_lines.append(value)

    if data_lines:
        events.append(_event_from_data_lines(data_lines))
    return events


def format_sse_data(data: str) -> str:
    """Format data as an SSE event compatible with OpenAI SDK streaming."""
    return "".join(f"data: {line}\n" for line in data.splitlines() or [""]) + "\n"


def format_openai_error_event(
    *,
    message: str,
    error_type: str,
    code: str | None,
    request_id: str | None = None,
) -> str:
    """Format a safe OpenAI-shaped error event for an already-open stream."""
    payload = {
        "error": {
            "message": message,
            "type": error_type,
            "param": None,
            "code": code,
        }
    }
    if request_id is not None:
        payload["request_id"] = request_id
    return format_sse_data(json.dumps(payload, separators=(",", ":")))


def format_responses_error_event(
    *,
    message: str,
    code: str | None,
    param: str | None = None,
    request_id: str | None = None,
    response_id: str | None = None,
    sequence_number: int = 0,
) -> str:
    """Format a safe Responses typed error event for an already-open stream."""
    payload: dict[str, object | None] = {
        "type": "error",
        "message": message,
        "code": code,
        "param": param,
        "sequence_number": sequence_number,
    }
    if response_id is not None:
        payload = {
            "type": "response.failed",
            "sequence_number": sequence_number,
            "response": {
                "id": response_id,
                "object": "response",
                "status": "failed",
                "error": {"code": code, "message": message},
            },
        }
    if request_id is not None:
        payload["request_id"] = request_id
    return format_sse_data(json.dumps(payload, separators=(",", ":")))


def with_streaming_usage_options(body: Mapping[str, Any]) -> dict[str, Any]:
    """Return a streaming upstream body that requests provider final usage metadata."""
    upstream_body = dict(body)
    upstream_body["stream"] = True
    stream_options = upstream_body.get("stream_options")
    if isinstance(stream_options, Mapping):
        upstream_body["stream_options"] = {
            **dict(stream_options),
            "include_usage": True,
        }
    else:
        upstream_body["stream_options"] = {"include_usage": True}
    return upstream_body


def _event_from_data_lines(data_lines: list[str]) -> ParsedSSEEvent:
    data = "\n".join(data_lines)
    json_body: Mapping[str, Any] | None = None
    is_done = data.strip() == "[DONE]"
    if not is_done:
        try:
            parsed = json.loads(data)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, Mapping):
            json_body = parsed

    return ParsedSSEEvent(
        data=data,
        raw_event=format_sse_data(data),
        json_body=json_body,
        is_done=is_done,
    )
