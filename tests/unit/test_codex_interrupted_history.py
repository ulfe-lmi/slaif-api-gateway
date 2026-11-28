"""Synthetic regressions for interrupted positional history; no captured content."""

import copy

import pytest

from slaif_gateway.config import Settings
from slaif_gateway.modules.clients.codex_0162 import (
    Codex0162ResponsesClientModule,
    codex_0162_lower_positional_tool_history,
)
from slaif_gateway.modules.codex_profile_data import load_codex_profile_file
from slaif_gateway.modules.servers.local_coding_vllm.adapter import prepare_vllm_body
from slaif_gateway.modules.servers.upstream_llm.adapter import prepare_upstream_llm_body
from slaif_gateway.services.responses_request_policy import (
    ResponsesRequestPolicy, ResponsesRequestPolicyError,
)
from tests.unit.test_codex_tool_history_replay_wiring import (
    ROOT, apply_body, base_model, call, custom, custom_call, custom_out,
    decl, fn, load_profiles_snapshot, module, ns, out, user,
)


def _history(kind="function", *, result="aborted by user", prefix=0):
    name = "alpha" if kind == "function" else "exec"
    declaration = fn(name) if kind == "function" else custom(name)
    tool_call = call if kind == "function" else custom_call
    output = out if kind == "function" else custom_out
    return {
        **base_model(),
        "input": [
            decl(ns("functions", declaration)),
            *[user("synthetic earlier history") for _ in range(prefix)],
            tool_call(name, "call-1", id_="fc-1"),
            user("synthetic steering while the tool is running"),
            output("call-1", result),
            user("synthetic retry"),
        ],
    }


@pytest.mark.parametrize("kind", ["function", "custom"])
@pytest.mark.parametrize("result_text", ["aborted by user", "ordinary bounded result"])
@pytest.mark.parametrize("prefix", [0, 227])
def test_interleaved_user_preserves_complete_history_and_binding(kind, result_text, prefix):
    body = _history(kind, result=result_text, prefix=prefix)
    original = copy.deepcopy(body)
    result, _ = apply_body(body, settings=Settings(RESPONSES_MAX_INPUT_ITEMS=512))
    assert body == original
    assert result.effective_body["input"] == module().normalize_responses(body).body["input"]
    facts = result.codex_tool_history
    assert facts.call_bindings == {
        "call-1": ("functions", "alpha" if kind == "function" else "exec", kind),
    }
    assert not facts.pending_call_ids


def test_multiple_pending_calls_interleaved_messages_and_reverse_results():
    body = _history()
    body["input"][2:2] = [call("alpha", "call-2", id_="fc-2"), user("more steering")]
    body["input"].insert(4, out("call-2", "ordinary result"))
    result, _ = apply_body(body)
    assert set(result.codex_tool_history.call_bindings) == {"call-1", "call-2"}
    assert not result.codex_tool_history.pending_call_ids


def test_interleaved_update_never_rebinds_an_earlier_call():
    body = _history()
    body["input"][3].update(name="alpha", namespace="functions")
    body["input"].insert(3, decl(ns("clock", fn("alpha"))))
    result, _ = apply_body(body)
    assert result.codex_tool_history.call_bindings == {
        "call-1": ("functions", "alpha", "function"),
    }
    assert not result.codex_tool_history.pending_call_ids


@pytest.mark.parametrize("fault", ["missing", "orphan", "duplicate", "wrong_kind", "before_call"])
def test_interleaved_user_never_satisfies_or_repairs_a_tool_call(fault):
    body = _history()
    if fault == "missing":
        del body["input"][3]
    elif fault == "orphan":
        body["input"][3]["call_id"] = "unowned-call"
    elif fault == "duplicate":
        body["input"].insert(4, out("call-1"))
    elif fault == "wrong_kind":
        body["input"][3] = custom_out("call-1")
    else:
        body["input"][1], body["input"][3] = body["input"][3], body["input"][1]
    with pytest.raises(ResponsesRequestPolicyError):
        apply_body(body)


@pytest.mark.parametrize("barrier", ["system", "developer", "compaction"])
def test_interleaved_user_does_not_allow_other_pending_boundaries(barrier):
    # Exercise the roundtrip guard directly for compaction as well: the
    # selected create profile independently rejects unqualified compaction.
    items = _history()["input"]
    items.insert(3, {"type": "compaction"} if barrier == "compaction" else {
        "type": "message", "role": barrier, "content": "ordinary instruction",
    })
    policy = ResponsesRequestPolicy(Settings(), client_spec=module().policy_spec)
    with pytest.raises(ResponsesRequestPolicyError) as exc:
        policy._validate_codex_tool_roundtrip_items(
            items,
            allow_codex_streaming_tool_events=True,
            codex_tool_call_bindings={"call-1": ("functions", "alpha", "function")},
        )
    assert exc.value.error_code == "responses_codex_tool_roundtrip_invalid"
    assert exc.value.param == "input[3]"


def test_legacy_profile_keeps_its_pending_user_boundary():
    legacy = Codex0162ResponsesClientModule(load_codex_profile_file(ROOT / "codex-0.167.0.json"))
    assert legacy.policy_spec.codex_tool_history_mode is None
    body = legacy.normalize_responses(_history()).body
    with pytest.raises(ResponsesRequestPolicyError) as exc:
        ResponsesRequestPolicy(Settings(), client_spec=legacy.policy_spec).apply(
            body, allow_codex_request_envelope=True, allow_codex_client_tools=True,
            allow_codex_streaming_tool_events=True,
        )
    assert exc.value.error_code == "responses_codex_tool_roundtrip_invalid"
    assert exc.value.param == "input[2]"


@pytest.mark.parametrize("transport", ["native", "portable", "preserve"])
def test_adapters_preserve_call_user_result_chronology(transport):
    result, _ = apply_body(_history())
    facts = result.codex_tool_history
    lowered = codex_0162_lower_positional_tool_history(result.effective_body, facts)
    original = copy.deepcopy(lowered)
    if transport == "native":
        wire, _ = prepare_vllm_body(lowered, tool_call_bindings=facts.call_bindings)
    else:
        profile_id = "responses-functions-v1" if transport == "portable" else "responses-passthrough-v1"
        wire, _ = prepare_upstream_llm_body(
            lowered, load_profiles_snapshot()[profile_id], tool_call_bindings=facts.call_bindings,
        )
    assert lowered == original
    assert [item.get("type", "message") for item in wire["input"]] == [
        "function_call", "message", "function_call_output", "message",
    ]
    assert wire["input"][0]["call_id"] == wire["input"][2]["call_id"] == "call-1"
    assert wire["input"][1] == lowered["input"][1]
    assert wire["input"][2]["output"] == "aborted by user"
