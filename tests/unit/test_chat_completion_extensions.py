"""Configurable generation options retain shape, provider, and admission fences."""

import copy
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from slaif_gateway.config import Settings
from slaif_gateway.main import create_app
from slaif_gateway.services.chat_completion_extensions import (
    ChatCompletionExtensionError,
    parse_chat_completion_extensions,
)
from slaif_gateway.services.input_token_estimation import canonical_json_bytes
from slaif_gateway.services.policy_errors import RequestPolicyError
from slaif_gateway.services.request_policy import ChatCompletionRequestPolicy
from tests.unit.test_v1_chat_completions_forwarding import _wire_pipeline


def rules():
    return {
        "chat_template_kwargs": {
            "providers": ["lan-qwen"],
            "value": {
                "kind": "object",
                "fields": {
                    "enable_thinking": {"required": True, "value": {"kind": "boolean"}},
                },
            },
        },
    }


def settings(**overrides):
    return Settings(CHAT_COMPLETION_EXTENSIONS_JSON=json.dumps(rules()), **overrides)


def body(value=False):
    return {
        "model": "classroom-cheap",
        "messages": [{"role": "user", "content": "Hello"}],
        "chat_template_kwargs": {"enable_thinking": value},
    }


def test_default_policy_still_rejects_extension():
    with pytest.raises(RequestPolicyError) as error:
        ChatCompletionRequestPolicy(Settings()).apply(body())
    assert error.value.error_code == "unknown_chat_completion_field"


@pytest.mark.parametrize("thinking", [False, True])
def test_configured_option_is_validated_preserved_and_counted(thinking):
    request = body(thinking)
    snapshot = copy.deepcopy(request)
    result = ChatCompletionRequestPolicy(settings()).apply(request)
    assert request == snapshot
    assert result.effective_body["chat_template_kwargs"] == snapshot["chat_template_kwargs"]
    assert result.estimated_non_message_input_fields == ("chat_template_kwargs",)
    assert result.estimated_non_message_input_bytes == len(canonical_json_bytes({
        "chat_template_kwargs": request["chat_template_kwargs"],
    }))


@pytest.mark.parametrize("invalid", [None, "false", 0, 1, [], {}])
def test_boolean_option_is_strict(invalid):
    with pytest.raises(ChatCompletionExtensionError):
        ChatCompletionRequestPolicy(settings()).apply(body(invalid))


def test_undeclared_nested_options_and_missing_required_option_reject():
    for value in [{}, {"enable_thinking": False, "another_option": True}]:
        request = body()
        request["chat_template_kwargs"] = value
        with pytest.raises(ChatCompletionExtensionError):
            ChatCompletionRequestPolicy(settings()).apply(request)


def test_another_scalar_option_can_be_added_without_code_or_estimation_bypass():
    config = {"min_p": {"providers": ["lan-qwen"], "value": {
        "kind": "number", "minimum": 0, "maximum": 1,
    }}}
    request = body()
    del request["chat_template_kwargs"]
    request["min_p"] = 0.1
    policy = ChatCompletionRequestPolicy(Settings(CHAT_COMPLETION_EXTENSIONS_JSON=json.dumps(config)))
    result = policy.apply(request)
    assert result.effective_body["min_p"] == 0.1
    assert result.estimated_non_message_input_fields == ("min_p",)
    assert result.estimated_non_message_input_bytes == len(canonical_json_bytes({"min_p": 0.1}))
    request["min_p"] = 2
    with pytest.raises(ChatCompletionExtensionError):
        policy.apply(request)


@pytest.mark.parametrize("provider,kind", [
    ("other-lan", "openai_compatible"), ("lan-qwen", "module"), ("openai", "openai_compatible"),
])
def test_provider_allowance_is_exact(provider, kind):
    extensions = parse_chat_completion_extensions(settings().CHAT_COMPLETION_EXTENSIONS_JSON)
    with pytest.raises(ChatCompletionExtensionError):
        extensions.enforce_provider(body(), SimpleNamespace(provider=provider, provider_kind=kind))
    extensions.enforce_provider({"messages": []}, SimpleNamespace(provider=provider, provider_kind=kind))


@pytest.mark.parametrize("field", [
    "model", "n", "temperature", "headers", "server_url", "browser", "web_search",
    "file_search", "computer_use", "code_interpreter", "image_generation",
])
def test_config_cannot_replace_core_fields_or_authority(field):
    config = {field: {"providers": ["lan-qwen"], "value": {"kind": "boolean"}}}
    with pytest.raises(ValidationError, match="bounded extension policy"):
        Settings(CHAT_COMPLETION_EXTENSIONS_JSON=json.dumps(config))


def test_hosted_authority_cannot_hide_inside_a_configured_object():
    config = rules()
    config["chat_template_kwargs"]["value"]["fields"]["web_search"] = {
        "required": False, "value": {"kind": "boolean"},
    }
    with pytest.raises(ValidationError, match="bounded extension policy"):
        Settings(CHAT_COMPLETION_EXTENSIONS_JSON=json.dumps(config))


@pytest.mark.parametrize("raw", [
    "[]", '{"x":{},"x":{}}', '{"x":{"providers":["openai"],"value":{"kind":"boolean"}}}',
    '{"x":{"providers":["lan-qwen","lan-qwen"],"value":{"kind":"boolean"}}}',
    '{"x":{"providers":[],"value":{"kind":"boolean"}}}',
    '{"x":{"providers":["lan-qwen"],"value":{"kind":"any"}}}',
    '{"x":{"providers":["lan-qwen"],"value":{"kind":"enum","values":[NaN]}}}',
    " " * 65537,
])
def test_bad_configuration_refuses_startup(raw):
    with pytest.raises(ValidationError, match="bounded extension policy"):
        Settings(CHAT_COMPLETION_EXTENSIONS_JSON=raw)


def test_large_document_and_long_output_use_existing_configuration_without_truncation():
    document = ("člen zakona; " * 40000)[:400000]
    request = body()
    request["messages"] = [{"role": "system", "content": document}]
    request["max_tokens"] = 16000
    configured = settings(
        CHAT_MAX_MESSAGE_CONTENT_BYTES=2097152,
        HARD_MAX_INPUT_TOKENS=262144,
        HARD_MAX_OUTPUT_TOKENS=32768,
    )
    result = ChatCompletionRequestPolicy(configured).apply(request)
    assert result.effective_body["messages"][0]["content"] == document
    assert result.effective_output_tokens == 16000


@pytest.mark.parametrize("allowed", [False, True])
def test_actual_gateway_preserves_extension_only_for_configured_provider(
    monkeypatch, respx_mock, allowed,
):
    app = create_app(settings())
    monkeypatch.setenv("LAN_QWEN_KEY", "fake-backend-key")
    state = _wire_pipeline(
        monkeypatch, app,
        provider="lan-qwen" if allowed else "other-lan",
        resolved_model="qwen",
        provider_kind="openai_compatible",
        provider_base_url="https://qwen.example.test/v1",
        provider_api_key_env_var="LAN_QWEN_KEY",
    )
    seen = []

    def upstream(request):
        seen.append(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer fake-backend-key"
        return httpx.Response(200, json={
            "id": "chatcmpl-fixture", "object": "chat.completion", "created": 1,
            "model": "qwen", "choices": [{"index": 0, "message": {
                "role": "assistant", "content": "OK",
            }, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12},
        })

    respx_mock.post("https://qwen.example.test/v1/chat/completions").mock(side_effect=upstream)
    with TestClient(app) as client:
        response = client.post("/v1/chat/completions", json=body(), headers={
            "Authorization": "Bearer fake-client-key",
        })
    if allowed:
        assert response.status_code == 200, response.text
        assert seen[0]["chat_template_kwargs"] == {"enable_thinking": False}
        assert len(state["reserve_calls"]) == len(state["finalize_calls"]) == 1
    else:
        assert response.status_code == 400, response.text
        assert response.json()["error"]["code"] == "invalid_chat_completion_extension"
        assert seen == []
        assert state["reserve_calls"] == []
