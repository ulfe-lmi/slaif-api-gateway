"""Closed display projections for installed transport and catalog metadata.

These documents describe a disposable read-only copy. They never register
profiles, load operator files, authorize a request, or contact a provider.
"""

import re

from slaif_gateway.modules.servers.local_coding.contract import parse_local_coding_route_contract
from slaif_gateway.modules.servers.local_coding_vllm.contract import parse_vllm_route_contract
from slaif_gateway.services.codex_qualification import parse_codex_profile_metadata
from slaif_gateway.services.responses_route_capabilities import parse_codex_context_admission

DISPLAY_GROUPS = frozenset({
    "local_coding", "local_coding_vllm", "upstream_llm",
    "provider_catalog_source", "codex_profile", "codex_context_admission",
})
_HEX = re.compile(r"[0-9a-f]{64}")
_PROFILE = re.compile(r"demo-profile-[0-9a-f]{24}")
_ROUTE = re.compile(r"demo[0-9a-f]{60}")


def selectors_valid(document: dict) -> bool:
    """Keep exclusive transport selectors exclusive in display copies too."""
    local = "local_coding" in document
    native = "local_coding_vllm" in document
    upstream = "upstream_llm" in document
    video = "vllm_chat_video" in document
    completion = "completion_service" in document
    return not (
        (local and native)
        or (upstream and (native or video or completion))
        or (video and (local or native or completion))
        or (completion and (local or native))
    )


def project(group: str, raw: object, seed: bytes, *, stored: bool = False) -> object:
    """Validate source data or independently re-prove its fictional form."""
    # Deferred import avoids a cycle; these are the SAME per-copy identity
    # functions used by the DB sanitizer and captured profile display file.
    from slaif_gateway.services.demo_snapshot_sanitize import (
        demo_profile_id, remap_hex64, remap_str_id,
    )

    if group == "provider_catalog_source":
        if not isinstance(raw, str) or raw not in {"openai", "openrouter"}:
            raise ValueError("Invalid catalog source")
        return raw
    if group == "codex_context_admission":
        parse_codex_context_admission({group: raw})
        return raw
    if group == "codex_profile":
        if parse_codex_profile_metadata({group: raw})[0] != "protocol_qualified":
            raise ValueError("Unknown public Codex profile")
        # Only the exact packaged public registry tuple can pass: no
        # operator-controlled strings or credentials are preserved.
        return dict(raw)
    if group in {"local_coding", "local_coding_vllm"}:
        parser = parse_local_coding_route_contract if group == "local_coding" else parse_vllm_route_contract
        parser({group: raw})
        result = dict(raw)
        if stored:
            if not _ROUTE.fullmatch(result["route_name"]):
                raise ValueError("Unmasked transport route")
        else:
            result["route_name"] = remap_str_id(seed, result["route_name"])
        return result
    if group == "upstream_llm":
        if (
            not isinstance(raw, dict)
            or set(raw) != {"version", "profile", "revision", "sha256"}
            or type(raw["version"]) is not int or raw["version"] != 1
            or type(raw["revision"]) is not int or not 1 <= raw["revision"] <= 2147483647
            or not isinstance(raw["sha256"], str) or not _HEX.fullmatch(raw["sha256"])
            or not isinstance(raw["profile"], str)
        ):
            raise ValueError("Invalid upstream profile selector")
        if stored:
            if not _PROFILE.fullmatch(raw["profile"]):
                raise ValueError("Unmasked upstream profile")
            return dict(raw)
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", raw["profile"]):
            raise ValueError("Invalid upstream profile identity")
        return dict(raw, profile=demo_profile_id(seed, raw["profile"]),
                    sha256=remap_hex64(seed, b"llm-profile", raw["sha256"]))
    raise ValueError("Unsupported display group")
