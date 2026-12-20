"""Installed display metadata is closed, fictional and copy-specific."""

import json

import pytest

from slaif_gateway.config import Settings
from slaif_gateway.services import demo_snapshot_sanitize as san
from slaif_gateway.services import demo_snapshot_files as files
from slaif_gateway.modules.servers.upstream_llm.profiles import load_profiles


def _transport(kind="local_coding"):
    return {kind: {
        "contract_version": "local-coding-v1" if kind == "local_coding" else "local-coding-vLLM",
        "route_name": "private-laboratory-route", "tool_policy_version": "responses-tool-policy-v1",
        "identity_mode": "static", "deployment_mode": "single_worker",
        "replay_mode": "process_local_inclusive_horizon_fail_closed",
    }}


@pytest.mark.parametrize("kind", ["local_coding", "local_coding_vllm"])
def test_transport_identity_masked_and_verified(kind):
    raw = _transport(kind)
    first = json.loads(san._transform_route_capabilities(raw, b"copy-one"))
    second = json.loads(san._transform_route_capabilities(raw, b"copy-two"))
    assert first[kind]["route_name"] != second[kind]["route_name"]
    assert "private-laboratory-route" not in json.dumps(first)
    assert san._verify_route_capabilities(first, frozenset())
    first[kind]["route_name"] = raw[kind]["route_name"]
    assert not san._verify_route_capabilities(first, frozenset())


def test_upstream_profile_matches_captured_display_file():
    profile = next(iter(load_profiles("").values()))
    selector = {"upstream_llm": {"version": 1, "profile": profile.profile_id,
                               "revision": profile.revision, "sha256": profile.sha256}}
    out = json.loads(san._transform_route_capabilities(selector, b"copy"))
    captured = json.loads(files._san_llm_profiles(json.dumps({
        "schema_version": 1, "profiles": [profile.model_dump()],
    }).encode(), b"copy"))["profiles"][0]
    assert out["upstream_llm"]["profile"] == captured["profile_id"]
    assert out["upstream_llm"]["sha256"] == captured["sha256"] != profile.sha256
    assert san._verify_route_capabilities(out, frozenset())
    assert not san._verify_route_capabilities(selector, frozenset())


def test_public_catalog_and_context_metadata_preserved():
    raw = {"provider_catalog_source": "openrouter", "codex_context_admission": "upstream"}
    assert json.loads(san._transform_route_capabilities(raw, b"copy")) == raw
    assert san._verify_route_capabilities(raw, frozenset())


@pytest.mark.parametrize("raw", [
    {"provider_catalog_source": "private-provider"},
    {"codex_context_admission": "anything"},
    {"upstream_llm": {"version": 1, "profile": "private-profile", "revision": 1,
                      "sha256": "x" * 64}},
    {"codex_profile": {"version": 2, "profile_id": "unknown", "fixture_sha256": "a" * 64}},
    {"local_coding": dict(_transport()["local_coding"], credential="secret")},
])
def test_invalid_display_metadata_stays_closed(raw):
    with pytest.raises(san.ds.DemoSnapshotError):
        san._transform_route_capabilities(raw, b"copy")
    assert not san._verify_route_capabilities(raw, frozenset())


def test_row_budget_configuration_bounds():
    defaults = Settings()
    assert defaults.DEMO_SNAPSHOT_MAX_ROWS_PER_TABLE == 100_000
    assert defaults.DEMO_SNAPSHOT_MAX_TOTAL_ROWS == 500_000
    configured = Settings(DEMO_SNAPSHOT_MAX_ROWS_PER_TABLE=1_000_000,
                          DEMO_SNAPSHOT_MAX_TOTAL_ROWS=2_000_000)
    assert configured.DEMO_SNAPSHOT_MAX_ROWS_PER_TABLE == 1_000_000
    for bad in [0, -1, 5_000_001]:
        with pytest.raises(ValueError):
            Settings(DEMO_SNAPSHOT_MAX_ROWS_PER_TABLE=bad)


def test_exclusive_transport_selectors_are_not_relaxed():
    raw = {**_transport(), **_transport("local_coding_vllm")}
    with pytest.raises(san.ds.DemoSnapshotError):
        san._transform_route_capabilities(raw, b"copy")
    assert not san._verify_route_capabilities(raw, frozenset())


def test_packaged_codex_declaration_is_public_and_preserved():
    from slaif_gateway.services.codex_profile_registry import build_codex_profile_declaration, PROFILE_ID
    raw = {"codex_profile": build_codex_profile_declaration(PROFILE_ID)}
    assert json.loads(san._transform_route_capabilities(raw, b"copy")) == raw
    assert san._verify_route_capabilities(raw, frozenset())


def test_function_tools_profile_display_uses_current_finite_encoding():
    raw = json.dumps({"schema_version": 1, "profiles": [{"profile_id": "custom-profile",
        "revision": 1, "instruction_placement": "preserve", "tool_encoding": "function_tools"}]}).encode()
    captured = files._san_llm_profiles(raw, b"copy")
    files._verify_json_policy(files.KIND_LLM_PROFILES, captured)
    assert json.loads(captured)["profiles"][0]["tool_encoding"] == "function_tools"
