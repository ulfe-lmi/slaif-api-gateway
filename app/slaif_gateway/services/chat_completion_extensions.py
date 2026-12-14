"""Operator-configured, bounded generation options for generic Chat providers."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from slaif_gateway.modules.compatibility_rules import (
    FEATURE_NAMES,
    MAX_VALUE_BYTES,
    CompatibilityRuleError,
    DialectRules,
    parse_dialect_rules,
)
from slaif_gateway.services.chat_completion_field_policy import CHAT_COMPLETION_FIELD_REGISTRY
from slaif_gateway.services.policy_errors import RequestPolicyError

_PROVIDER = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
_CONFIG_ERROR = "CHAT_COMPLETION_EXTENSIONS_JSON is not a valid bounded extension policy"
_HOSTED_AUTHORITY_NAMES = frozenset({
    "browser", "browser_use", "computer", "computer_use", "web_search", "file_search",
    "code_interpreter", "image_generation",
})


def _transport_or_hosted_name(name: str) -> bool:
    return (
        name in {"url", "host", "port", "route"}
        or "url" in name
        or name in _HOSTED_AUTHORITY_NAMES
    )


def _check_transport_names(value: object) -> None:
    """Generation rules cannot describe transport destinations at any depth."""
    if isinstance(value, dict):
        fields = value.get("fields", {}) if value.get("kind") == "object" else {}
        if isinstance(fields, dict):
            for name in fields:
                if _transport_or_hosted_name(name):
                    raise ValueError(_CONFIG_ERROR)
        for nested in value.values():
            _check_transport_names(nested)
    elif isinstance(value, list):
        for nested in value:
            _check_transport_names(nested)


class ChatCompletionExtensionError(RequestPolicyError):
    error_code = "invalid_chat_completion_extension"


@dataclass(frozen=True)
class ChatCompletionExtensions:
    dialect: DialectRules
    providers: tuple[tuple[str, frozenset[str]], ...]

    @property
    def names(self) -> frozenset[str]:
        return frozenset(name for name, _ in self.providers)

    def validate(self, body: Mapping) -> None:
        try:
            self.dialect.split(body, "request")
        except CompatibilityRuleError as error:
            raise ChatCompletionExtensionError(
                "A configured Chat Completions extension has an invalid value.",
                param=error.field,
            ) from None

    def enforce_provider(self, body: Mapping, route: object) -> None:
        for field, providers in self.providers:
            if field not in body:
                continue
            if (
                getattr(route, "provider_kind", None) != "openai_compatible"
                or getattr(route, "provider", None) not in providers
            ):
                raise ChatCompletionExtensionError(
                    "This Chat Completions extension is not enabled for the selected provider.",
                    param=field,
                )


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(_CONFIG_ERROR)
        result[key] = value
    return result


@lru_cache(maxsize=32)
def parse_chat_completion_extensions(raw: str) -> ChatCompletionExtensions:
    """Compile environment JSON once; no files, imports, or executable rules."""
    try:
        if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_VALUE_BYTES:
            raise ValueError(_CONFIG_ERROR)
        document = json.loads(raw, object_pairs_hook=_unique_object) if raw else {}
        if not isinstance(document, dict) or len(document) > 16:
            raise ValueError(_CONFIG_ERROR)
        fields = {}
        providers = []
        for name, entry in sorted(document.items()):
            if (
                name in CHAT_COMPLETION_FIELD_REGISTRY
                or _transport_or_hosted_name(name)
                or not isinstance(entry, dict)
                or set(entry) != {"providers", "value"}
            ):
                raise ValueError(_CONFIG_ERROR)
            allowed = entry["providers"]
            if (
                not isinstance(allowed, list)
                or not 1 <= len(allowed) <= 32
                or any(not isinstance(p, str) or not _PROVIDER.fullmatch(p) for p in allowed)
                or len(set(allowed)) != len(allowed)
                or {"openai", "openrouter"}.intersection(allowed)
            ):
                raise ValueError(_CONFIG_ERROR)
            fields[name] = {"action": "preserve", "value": entry["value"]}
            _check_transport_names(entry["value"])
            providers.append((name, frozenset(allowed)))
        dialect = parse_dialect_rules({
            "features": {name: False for name in FEATURE_NAMES},
            "extensions": {"request": fields},
            "custom_tools": [],
        })
        return ChatCompletionExtensions(dialect, tuple(providers))
    except (ValueError, TypeError, UnicodeError, RecursionError, CompatibilityRuleError):
        raise ValueError(_CONFIG_ERROR) from None
