"""Ordinary no-tool SSE through the actual API/routing/stream/accounting boundary."""

import copy
import json
import asyncio

import pytest
from fastapi.testclient import TestClient

from slaif_gateway.main import create_app
from slaif_gateway.providers.streaming import (
    ResponsesStreamEventValidator,
    ResponsesStreamValidationProfile,
)
from slaif_gateway.schemas.providers import ProviderUsage
from tests.unit.test_v1_responses_quota import (
    _response_stream_chunk,
    _responses_request,
    _wire_auth_and_db,
    _wire_streaming_gateway,
    _wire_streaming_route,
    _wire_successful_route_pricing_quota,
)


def text_events(reasoning="content", metadata=True):
    events = [
        {"type": t, "response": {"id": "resp_text", "status": "in_progress", "output": []}}
        for t in ("response.created", "response.in_progress")
    ]
    output = []
    for kind in (["reasoning"] if reasoning else []) + ["message"]:
        index = len(output)
        identity = "rs_text" if kind == "reasoning" else "msg_text"
        added = {"type": kind, "id": identity, "status": "in_progress", "content": []}
        if kind == "message":
            added["role"] = "assistant"
        else:
            added["summary"] = []
        events.append({"type": "response.output_item.added", "output_index": index, "item": added})
        summary = kind == "reasoning" and reasoning == "summary"
        part_kind = (
            "summary_text"
            if summary
            else ("output_text" if kind == "message" else "reasoning_text")
        )
        family = "reasoning_summary_part" if summary else "content_part"
        text_family = (
            "reasoning_summary_text"
            if summary
            else ("output_text" if kind == "message" else "reasoning_text")
        )
        coordinates = {
            "item_id": identity,
            "output_index": index,
            "summary_index" if summary else "content_index": 0,
        }
        text = "synthetic thought" if kind == "reasoning" else "An important sentence."
        part = {"type": part_kind, "text": text}
        if metadata and kind == "message":
            part["metadata"] = {
                "original_text": "An importannt sentence.",
                "edits": [
                    {"start": 3, "end": 13, "replacement": "important"},
                ],
            }
        events.extend(
            [
                {
                    "type": "response." + family + ".added",
                    **coordinates,
                    "part": {"type": part_kind, "text": ""},
                },
                {"type": "response." + text_family + ".delta", **coordinates, "delta": text},
                {"type": "response." + text_family + ".done", **coordinates, "text": text},
                {"type": "response." + family + ".done", **coordinates, "part": part},
            ]
        )
        done = {**added, "status": "completed", "content": [] if summary else [part]}
        if summary:
            done["summary"] = [part]
        events.append({"type": "response.output_item.done", "output_index": index, "item": done})
        output.append(done)
    events.append(
        {
            "type": "response.completed",
            "response": {
                "id": "resp_text",
                "status": "completed",
                "output": output,
                "usage": {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7},
            },
        }
    )
    return [{**event, "sequence_number": i} for i, event in enumerate(events)]


def validator():
    return ResponsesStreamEventValidator(
        ResponsesStreamValidationProfile(text_lifecycle_events=True)
    )


def setup_stream(monkeypatch, events, *, finalize_error=None, provider_error=None, usage=None):
    app = create_app()
    _wire_auth_and_db(monkeypatch, app)
    _wire_successful_route_pricing_quota(monkeypatch)
    _wire_streaming_route(monkeypatch)
    chunks = [
        _response_stream_chunk(
            e,
            usage=(
                (usage or ProviderUsage(prompt_tokens=5, completion_tokens=2, total_tokens=7))
                if e["type"] in {"response.completed", "response.incomplete"}
                else None
            ),
        )
        for e in events
    ]
    state, _, reservation = _wire_streaming_gateway(
        monkeypatch,
        chunks=chunks,
        finalize_error=finalize_error,
        provider_error=provider_error,
    )
    return app, state, reservation


def run_stream(monkeypatch, events, *, finalize_error=None, provider_error=None, usage=None):
    app, state, reservation = setup_stream(
        monkeypatch,
        events,
        finalize_error=finalize_error,
        provider_error=provider_error,
        usage=usage,
    )
    response = TestClient(app).post("/v1/responses", json={**_responses_request(), "stream": True})
    observed = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: {")
    ]
    return response, observed, state, reservation


@pytest.mark.parametrize("reasoning", [None, "content", "summary"])
@pytest.mark.parametrize("metadata", [False, True])
def test_plain_client_stream_preserves_lifecycles_and_metadata_and_settles_once(
    monkeypatch, reasoning, metadata
):
    events = text_events(reasoning, metadata)
    original = copy.deepcopy(events)
    response, observed, state, reservation = run_stream(monkeypatch, events)
    assert response.status_code == 200
    assert observed == original
    assert events == original
    assert len(state["provider_completed_calls"]) == len(state["finalize_calls"]) == 1
    assert state["streaming_estimate_calls"] == state["failure_calls"] == []
    assert state["rate_release_calls"] == [(reservation, True)]
    assert "tools" not in state["stream_calls"][0].body
    if metadata:
        part = observed[-1]["response"]["output"][-1]["content"][0]
        original = part["metadata"]["original_text"]
        edit = part["metadata"]["edits"][0]
        assert original[edit["start"] : edit["end"]] == "importannt"
        assert (
            original[: edit["start"]] + edit["replacement"] + original[edit["end"] :]
            == part["text"]
        )


@pytest.mark.parametrize(
    "kind", ["function_call", "custom_tool_call", "web_search_call", "mcp_call"]
)
@pytest.mark.parametrize("placement", ["added", "terminal"])
def test_undeclared_tool_output_denied_even_without_tool_lifecycle(monkeypatch, kind, placement):
    events = text_events(None)
    tool = {
        "type": kind,
        "id": "tool_denied",
        "call_id": "call_denied",
        "name": "exec",
        "arguments": "{}",
        "status": "completed",
    }
    if placement == "added":
        events[2]["item"] = tool
    else:
        events = events[:2] + [
            {**events[-1], "response": {**events[-1]["response"], "output": [tool]}}
        ]
    _, observed, state, _ = run_stream(monkeypatch, events)
    assert observed[-1]["type"] == "response.failed"
    assert state["finalize_calls"] == []


@pytest.mark.parametrize(
    "fault",
    [
        "duplicate_id",
        "wrong_index",
        "missing_part_done",
        "wrong_text",
        "wrong_terminal",
        "duplicate_sequence",
        "opaque_reasoning",
        "wrong_final_text",
        "missing_item_done",
        "bool_index",
    ],
)
def test_malformed_lifecycle_fails_before_success_accounting(monkeypatch, fault):
    events = text_events()
    if fault == "duplicate_id":
        events[8]["item"]["id"] = "rs_text"
    elif fault == "wrong_index":
        events[3]["output_index"] = 9
    elif fault == "missing_part_done":
        del events[6]
    elif fault == "wrong_text":
        events[6]["part"]["text"] = "contradictory"
    elif fault == "wrong_terminal":
        events[-1]["response"]["id"] = "resp_different"
    elif fault == "duplicate_sequence":
        events[4]["sequence_number"] = events[3]["sequence_number"]
    elif fault == "wrong_final_text":
        events[-1] = copy.deepcopy(events[-1])
        events[-1]["response"]["output"][0]["content"][0]["text"] = "contradictory"
    elif fault == "missing_item_done":
        del events[7]
    elif fault == "bool_index":
        events[3]["output_index"] = False
    else:
        events[2]["item"]["encrypted_content"] = "unapproved opaque material"
    _, observed, state, _ = run_stream(monkeypatch, events)
    assert observed[-1]["type"] == "response.failed"
    assert state["finalize_calls"] == []


def test_truncated_stream_never_emits_completed_and_releases_rate_slot(monkeypatch):
    _, observed, state, reservation = run_stream(monkeypatch, text_events()[:5])
    assert observed[-1]["type"] == "response.failed"
    assert state["finalize_calls"] == []
    assert len(state["streaming_estimate_calls"]) == 1
    assert state["rate_release_calls"] == [(reservation, True)]


def test_finalization_failure_holds_completed_terminal(monkeypatch):
    from slaif_gateway.services.accounting import AccountingError

    _, observed, state, _ = run_stream(
        monkeypatch, text_events(), finalize_error=AccountingError("synthetic")
    )
    assert observed[-1]["type"] == "response.failed"
    assert not any(event["type"] == "response.completed" for event in observed)
    assert len(state["recovery_failure_calls"]) == 1


@pytest.mark.parametrize("reasoning", [None, "content", "summary"])
def test_typed_text_cancellation_preserves_estimated_usage_and_releases_slot(
    monkeypatch, reasoning
):
    _, observed, state, reservation = run_stream(
        monkeypatch,
        text_events(reasoning)[:5],
        provider_error=asyncio.CancelledError(),
    )
    assert not any(event["type"] == "response.completed" for event in observed)
    assert state["finalize_calls"] == state["failure_calls"] == []
    assert len(state["streaming_estimate_calls"]) == 1
    assert state["streaming_estimate_calls"][0]["error_type"] == "client_disconnected"
    assert state["rate_release_calls"] == [(reservation, True)]


@pytest.mark.parametrize("reasoning", [None, "content", "summary"])
@pytest.mark.parametrize("event_type", ["response.incomplete", "response.completed"])
def test_usage_backed_output_limit_terminal_retains_its_status_and_metadata(
    monkeypatch, reasoning, event_type
):
    events = text_events(reasoning)
    events[-1]["type"] = event_type
    events[-1]["response"]["status"] = "incomplete"
    events[-1]["response"]["incomplete_details"] = {"reason": "max_output_tokens"}
    app, state, _ = setup_stream(monkeypatch, events)
    response = TestClient(app).post("/v1/responses", json={**_responses_request(), "stream": True})
    observed = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: {")
    ]
    assert observed == events
    assert len(state["finalize_calls"]) == 1


@pytest.mark.parametrize("valid_terminal", [True, False])
@pytest.mark.parametrize("event_type", ["response.incomplete", "response.completed"])
def test_partially_generated_item_can_only_finish_as_usage_backed_incomplete(
    monkeypatch, valid_terminal, event_type
):
    events = text_events(None)
    partial = copy.deepcopy(events[-1]["response"]["output"][0])
    partial["status"] = "incomplete"
    events = events[:5] + [
        {
            "type": "response.output_item.done",
            "output_index": 0,
            "item": partial,
            "sequence_number": 5,
        },
        {
            "type": event_type if valid_terminal else "response.completed",
            "sequence_number": 6,
            "response": {
                "id": "resp_text",
                "status": "incomplete" if valid_terminal else "completed",
                "incomplete_details": {"reason": "max_output_tokens"} if valid_terminal else None,
                "output": [partial],
                "usage": {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7},
            },
        },
    ]
    _, observed, state, _ = run_stream(monkeypatch, events)
    if valid_terminal:
        assert observed == events
        assert len(state["finalize_calls"]) == 1
    else:
        assert observed[-1]["type"] == "response.failed"
        assert state["finalize_calls"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {"type": []},
        {"type": "response.output_item.added", "item": {"type": {}}, "output_index": 0},
        {
            "type": "response.output_text.delta",
            "item_id": [],
            "output_index": 0,
            "content_index": 0,
            "delta": "x",
        },
        {
            "type": "response.completed",
            "response": {"output": [{"type": "message", "role": "assistant", "content": False}]},
        },
    ],
)
def test_malformed_structures_fail_closed_without_exceptions(payload):
    v = validator()
    for event in text_events(None)[:3]:
        assert v.validate(event)
    assert not v.validate(payload)


def test_validator_does_not_create_replay_authority():
    v = validator()
    assert all(v.validate(event) for event in text_events())
    assert v.take_replay_reference_candidates() == ()


def test_official_openai_client_consumes_ordinary_stream_and_keeps_repair_metadata(monkeypatch):
    from openai import OpenAI

    events = text_events()
    app, state, _ = setup_stream(monkeypatch, events)
    with OpenAI(
        api_key="synthetic",
        base_url="http://testserver/v1",
        http_client=TestClient(app),
        max_retries=0,
    ) as client:
        observed = list(
            client.responses.create(
                model="classroom-responses",
                input="synthetic",
                store=False,
                stream=True,
            )
        )
    assert [e.type for e in observed] == [e["type"] for e in events]
    completed = observed[-1].model_dump(exclude_unset=True)
    assert (
        completed["response"]["output"][-1]["content"][0]["metadata"]
        == (events[-1]["response"]["output"][-1]["content"][0]["metadata"])
    )
    assert len(state["finalize_calls"]) == 1


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_nonfinite_extension_metadata_is_rejected(value):
    assert not validator().validate({"type": "response.created", "metadata": {"value": value}})


def test_ordinary_stream_resource_budgets_apply_to_extensions_and_aggregate_deltas():
    from slaif_gateway.providers.responses_text_stream import ResponsesTextStreamValidator

    def small():
        return ResponsesTextStreamValidator(
            max_delta_bytes=8,
            max_text_bytes=64,
            max_parts=4,
            max_items=4,
            max_index=100,
        )

    assert not small().validate({"type": "response.created", "metadata": "x" * 300})
    assert not small().validate({"type": "response.output_text.delta", "delta": "x" * 9})
    v = small()
    for _ in range(8):
        assert v.validate({"type": "response.output_text.delta", "delta": "x" * 8})
    assert not v.validate({"type": "response.output_text.delta", "delta": "x"})


def test_legacy_delta_wire_cannot_bypass_lifecycle_start_consistency():
    v = validator()
    assert v.validate(text_events(None)[0])
    assert v.validate({"type": "response.output_text.delta", "delta": "legacy"})
    assert not v.validate(text_events(None)[2])


@pytest.mark.parametrize("malformed", [None, {"type": []}])
def test_malformed_event_clears_any_previous_codex_wire_repair(malformed):
    from tests.unit.test_responses_streaming_repair_output_indices import (
        _validator,
        _item_event,
        _function_item,
    )

    v = _validator()
    assert v.validate(_item_event("added", _function_item(), seq=0))
    assert not v.validate(malformed)
    assert v.take_repaired_payload() is None


@pytest.mark.parametrize("event_type", ["response.incomplete", "response.completed"])
@pytest.mark.parametrize("field", ["server_url", "call_id", "arguments"])
def test_output_limit_extensions_cannot_smuggle_tool_authority(event_type, field):
    from tests.unit.test_responses_output_limited_terminal import terminal

    event = terminal(event_type)
    event["response"]["output"][0][field] = "synthetic tool authority"
    assert not validator().validate(event)
