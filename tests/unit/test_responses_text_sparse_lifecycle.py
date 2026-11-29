"""Sparse ordinary producer lifecycles through API validation/accounting.

Synthetic text only. The opening event shapes reproduce the owner's direct
18023 observation: no output_index, and reasoning deltas without part.added.
"""

import copy

import pytest

from slaif_gateway.providers.streaming import (
    ResponsesStreamEventValidator,
    ResponsesStreamValidationProfile,
)
from slaif_gateway.schemas.providers import ProviderUsage
from tests.unit.test_responses_text_lifecycle import run_stream, setup_stream, text_events


def sparse_events(reasoning="content", *, sparse_message=False, omit_part_indices=True):
    events = copy.deepcopy(text_events(reasoning))
    result = []
    reasoning_done = None
    for event in events:
        identity = event.get("item_id", event.get("item", {}).get("id"))
        sparse = identity == "rs_text" or (sparse_message and identity == "msg_text")
        if sparse and event["type"] not in {
            "response.output_item.added", "response.output_item.done",
        } and not event["type"].endswith(".delta"):
            continue
        event.pop("output_index", None)
        if omit_part_indices:
            event.pop("content_index", None)
            event.pop("summary_index", None)
        if event.get("item", {}).get("type") == "reasoning":
            event["item"]["encrypted_content"] = ""
            if event["type"].endswith(".done"):
                event["item"].pop("status", None)
                reasoning_done = event
                continue
        if event["type"] == "response.output_item.done" and reasoning_done is not None:
            result.append(reasoning_done)
            reasoning_done = None
        result.append(event)
    return [{**event, "sequence_number": i} for i, event in enumerate(result)]


def direct_repair_events():
    """Owner-supplied complete 138-event shape; reasoning replaced consistently.

    No captured reasoning, IDs, credentials or request body are retained.
    Field presence, ordering, empty deltas, usage and repair coordinates match
    the supplied direct-stream description. There is no [DONE] frame.
    """
    events = [
        {"type": kind, "response": {
            "id": "resp_fixture_1", "object": "response", "status": "in_progress",
        }} for kind in ["response.created", "response.in_progress"]
    ]
    reasoning = {
        "id": "rs_fixture_2", "summary": [], "type": "reasoning", "content": [],
        "encrypted_content": "", "status": "in_progress",
    }
    events.append({"type": "response.output_item.added", "item": reasoning})
    deltas = ["synthetic "] * 119 + ["\n"]
    events.extend({
        "type": "response.reasoning_text.delta", "delta": text,
        "item_id": "rs_fixture_2", "content_index": 0,
    } for text in deltas)
    message = {
        "content": [], "id": "msg_fixture_3", "role": "assistant",
        "status": "in_progress", "type": "message",
    }
    events.append({"type": "response.output_item.added", "item": message})
    events.append({
        "type": "response.content_part.added", "item_id": "msg_fixture_3",
        "part": {"type": "output_text", "text": ""},
    })
    answer = "To je zelo pomembno."
    events.extend({
        "type": "response.output_text.delta", "item_id": "msg_fixture_3", "delta": text,
    } for text in [answer] + [""] * 7)
    finished_reasoning = {**reasoning, "content": [{
        "text": "".join(deltas), "type": "reasoning_text",
    }]}
    finished_reasoning.pop("status")
    events.append({"type": "response.output_item.done", "item": finished_reasoning})
    part = {"type": "output_text", "annotations": [], "text": answer}
    events.append({"type": "response.output_text.done", "item_id": "msg_fixture_3", "text": answer})
    events.append({"type": "response.content_part.done", "item_id": "msg_fixture_3", "part": part})
    finished_message = {**message, "status": "completed", "content": [part]}
    events.append({"type": "response.output_item.done", "item": finished_message})
    events.append({
        "type": "response.completed",
        "response": {
            "id": "resp_fixture_1", "object": "response", "created_at": 1795983800,
            "status": "completed", "model": "qwen38-27b",
            "output": [finished_reasoning, finished_message],
            "usage": {"input_tokens": 67, "output_tokens": 131, "total_tokens": 198,
                      "input_tokens_details": {"cached_tokens": 0}},
            "llm_language_repair": {
                "version": 1, "status": "complete", "offset_unit": "unicode_codepoints",
                "output_index": 1, "content_index": 0,
                "original_text": "To je zelo pomembnno.",
                "edits": [{"original_start": 11, "original_end": 20,
                           "repaired_start": 11, "repaired_end": 19, "replacement": "pomembno"}],
            },
        },
        "timings": {
            "cache_n": 0, "prompt_n": 67, "prompt_ms": 407.963,
            "prompt_per_token_ms": 6.089, "prompt_per_second": 164.23057973394646,
            "predicted_n": 131, "predicted_ms": 2450.77,
            "predicted_per_token_ms": 18.85213076923077,
            "predicted_per_second": 53.04440183664201,
            "draft_n": 117, "draft_n_accepted": 91,
        },
    })
    assert len(events) == 138
    return [{**event, "sequence_number": i} for i, event in enumerate(events)]


def test_complete_direct_repair_format_preserves_usage_and_exact_edit_integrity(monkeypatch):
    events = direct_repair_events()
    original = copy.deepcopy(events)
    usage = ProviderUsage(prompt_tokens=67, completion_tokens=131, total_tokens=198)
    _, observed, state, _ = run_stream(monkeypatch, events, usage=usage)
    assert observed == events == original
    assert len(state["finalize_calls"]) == 1
    assert state["provider_completed_calls"][0]["usage"] == usage
    response = observed[-1]["response"]
    metadata = response["llm_language_repair"]
    edit = metadata["edits"][0]
    text = response["output"][1]["content"][0]["text"]
    source = metadata["original_text"]
    assert source[:edit["original_start"]] + edit["replacement"] + source[edit["original_end"]:] == text
    assert text[edit["repaired_start"]:edit["repaired_end"]] == edit["replacement"]


def test_official_sdk_consumes_complete_sparse_repair_stream(monkeypatch):
    from fastapi.testclient import TestClient
    from openai import OpenAI

    events = direct_repair_events()
    app, state, _ = setup_stream(monkeypatch, events, usage=ProviderUsage(
        prompt_tokens=67, completion_tokens=131, total_tokens=198,
    ))
    with OpenAI(api_key="synthetic", base_url="http://testserver/v1",
                http_client=TestClient(app), max_retries=0) as client:
        observed = list(client.responses.create(
            model="classroom-responses", input="synthetic", store=False, stream=True,
        ))
    assert [e.type for e in observed] == [e["type"] for e in events]
    terminal = observed[-1].model_dump(exclude_unset=True)
    assert terminal["response"]["llm_language_repair"] == events[-1]["response"]["llm_language_repair"]
    assert terminal["response"]["usage"]["total_tokens"] == 198
    assert len(state["finalize_calls"]) == 1


@pytest.mark.parametrize("reasoning", [None, "content", "summary"])
@pytest.mark.parametrize("sparse_message", [False, True])
def test_sparse_stream_forwards_exact_events_metadata_and_settles_once(
    monkeypatch, reasoning, sparse_message,
):
    events = sparse_events(reasoning, sparse_message=sparse_message)
    original = copy.deepcopy(events)
    response, observed, state, _ = run_stream(monkeypatch, events)
    assert response.status_code == 200
    assert observed == original == events
    assert len(state["finalize_calls"]) == 1
    v = ResponsesStreamEventValidator(ResponsesStreamValidationProfile(text_lifecycle_events=True))
    assert all(v.validate(e) for e in events)
    assert v.take_repaired_payload() is None
    assert v.take_replay_reference_candidates() == ()


@pytest.mark.parametrize("event_type", ["response.completed", "response.incomplete"])
def test_sparse_output_limit_keeps_status_usage_and_metadata(monkeypatch, event_type):
    events = sparse_events()
    events[-1]["type"] = event_type
    events[-1]["response"].update(
        status="incomplete", incomplete_details={"reason": "max_output_tokens"},
    )
    _, observed, state, _ = run_stream(monkeypatch, events)
    assert observed == events
    assert len(state["finalize_calls"]) == 1


@pytest.mark.parametrize("value", [None, False, -1, "0", 7])
@pytest.mark.parametrize("where", ["added", "delta", "done"])
def test_supplied_invalid_positions_are_never_inferred_or_overwritten(
    monkeypatch, value, where,
):
    events = sparse_events()
    event = next(e for e in events if e["type"] == {
        "added": "response.output_item.added",
        "delta": "response.reasoning_text.delta",
        "done": "response.output_item.done",
    }[where])
    event["output_index"] = value
    _, observed, state, _ = run_stream(monkeypatch, events)
    assert observed[-1]["type"] == "response.failed"
    assert state["finalize_calls"] == []


@pytest.mark.parametrize("fault", [
    "unknown_delta_id", "unknown_done_id", "duplicate_item_id", "part_gap",
    "wrong_done_text", "wrong_terminal_text", "terminal_order", "missing_item_done",
    "missing_explicit_part_done", "late_part_added", "duplicate_sequence",
    "undeclared_tool", "opaque_reasoning",
])
def test_sparse_format_preserves_identity_order_closure_and_authority_guards(monkeypatch, fault):
    events = sparse_events()
    delta = next(e for e in events if e["type"] == "response.reasoning_text.delta")
    done = next(e for e in events if e["type"] == "response.output_item.done")
    if fault == "unknown_delta_id":
        delta["item_id"] = "rs_unknown"
    elif fault == "unknown_done_id":
        done["item"] = {**done["item"], "id": "rs_unknown"}
    elif fault == "duplicate_item_id":
        next(e for e in events if e.get("item", {}).get("type") == "message")["item"]["id"] = "rs_text"
    elif fault == "part_gap":
        delta["content_index"] = 1
    elif fault == "wrong_done_text":
        done["item"] = copy.deepcopy(done["item"])
        done["item"]["content"][0]["text"] = "contradictory"
    elif fault == "wrong_terminal_text":
        events[-1] = copy.deepcopy(events[-1])
        events[-1]["response"]["output"][0]["content"][0]["text"] = "contradictory"
    elif fault == "terminal_order":
        events[-1]["response"]["output"].reverse()
    elif fault == "missing_item_done":
        events.remove(done)
    elif fault == "missing_explicit_part_done":
        events = [e for e in events if e["type"] != "response.content_part.done"]
    elif fault == "late_part_added":
        events.insert(events.index(delta) + 1, {
            "type": "response.content_part.added", "item_id": "rs_text",
            "content_index": 0, "part": {"type": "reasoning_text", "text": ""},
        })
    elif fault == "duplicate_sequence":
        delta["sequence_number"] = 1
    elif fault == "undeclared_tool":
        events[2]["item"].update(type="function_call", name="synthetic", call_id="call_synthetic")
    else:
        events[2]["item"]["encrypted_content"] = "opaque"
    if fault != "duplicate_sequence":
        events = [{**e, "sequence_number": i} for i, e in enumerate(events)]
    _, observed, state, _ = run_stream(monkeypatch, events)
    assert observed[-1]["type"] == "response.failed"
    assert state["finalize_calls"] == []


def test_sparse_validation_honors_explicit_required_index_profile():
    v = ResponsesStreamEventValidator(ResponsesStreamValidationProfile(
        text_lifecycle_events=True, require_output_indices=True,
    ))
    events = sparse_events()
    assert v.validate(events[0]) and v.validate(events[1])
    assert not v.validate(events[2])


def test_mixed_present_and_absent_positions_share_one_binding(monkeypatch):
    events = sparse_events(omit_part_indices=False)
    for event in events:
        identity = event.get("item_id", event.get("item", {}).get("id"))
        if identity and event["sequence_number"] % 2:
            event["output_index"] = 0 if identity == "rs_text" else 1
    _, observed, state, _ = run_stream(monkeypatch, events)
    assert observed == events
    assert len(state["finalize_calls"]) == 1


@pytest.mark.parametrize("value", [None, False, -1, "0", 7])
def test_explicit_invalid_part_positions_are_not_inferred(monkeypatch, value):
    events = sparse_events()
    next(e for e in events if e["type"] == "response.reasoning_text.delta")["content_index"] = value
    _, observed, state, _ = run_stream(monkeypatch, events)
    assert observed[-1]["type"] == "response.failed"
    assert state["finalize_calls"] == []


def test_missing_part_position_is_denied_when_two_parts_are_open(monkeypatch):
    events = sparse_events(None)
    added = next(e for e in events if e["type"] == "response.content_part.added")
    second = {**copy.deepcopy(added), "content_index": 1}
    events.insert(events.index(added) + 1, second)
    events = [{**e, "sequence_number": i} for i, e in enumerate(events)]
    _, observed, state, _ = run_stream(monkeypatch, events)
    assert observed[-1]["type"] == "response.failed"
    assert state["finalize_calls"] == []
