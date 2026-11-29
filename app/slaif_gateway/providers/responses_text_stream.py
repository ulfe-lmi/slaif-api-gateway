"""Bounded ordinary message/visible-reasoning SSE lifecycle validation.

This has no tools, execution, replay references, persistence or wire rewriting.
Provider extension attributes are inert JSON; semantic item/part types and text
are checked independently and original events remain the forwarding truth.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
import json

_TOOL_AUTHORITY_FIELDS = frozenset(
    {
        "call_id",
        "arguments",
        "namespace",
        "name",
        "server_url",
        "server_label",
        "authorization",
        "headers",
        "approval_request_id",
        "tools",
    }
)


@dataclass(slots=True)
class _Part:
    kind: str
    text: str
    text_done: bool = False
    closed: bool = False
    explicit_boundary: bool = True


@dataclass(slots=True)
class _Item:
    index: int
    kind: str
    parts: dict[tuple[str, int], _Part] = field(default_factory=dict)
    closed: bool = False
    final_status: str | None = None


class ResponsesTextStreamValidator:
    def __init__(
        self,
        *,
        max_delta_bytes: int,
        max_text_bytes: int,
        max_parts: int,
        max_items: int,
        max_index: int,
        require_output_indices: bool = False,
    ) -> None:
        self.max_delta_bytes = max_delta_bytes
        self.max_text_bytes = max_text_bytes
        self.max_parts = max_parts
        self.max_items = max_items
        self.max_index = max_index
        self.require_output_indices = require_output_indices
        self.items: dict[str, _Item] = {}
        self.response_id: str | None = None
        self.created = False
        self.terminal = False
        self.last_sequence: int | None = None
        self.text_bytes = 0
        self.legacy_deltas = False

    def _index(self, value) -> bool:
        return type(value) is int and 0 <= value <= self.max_index

    @staticmethod
    def _id(value) -> bool:
        return (
            isinstance(value, str)
            and 0 < len(value) <= 256
            and value[0].isalnum()
            and value.isascii()
            and all(c.isalnum() or c in "._:-" for c in value)
        )

    def _text(self, value, limit=None) -> bool:
        try:
            return isinstance(value, str) and len(value.encode("utf-8")) <= (
                self.max_text_bytes if limit is None else limit
            )
        except UnicodeError:
            return False

    def _shape(self, item):
        if not isinstance(item, Mapping) or not isinstance(item.get("type"), str):
            return None
        if item["type"] not in {"message", "reasoning"}:
            return None
        if _TOOL_AUTHORITY_FIELDS.intersection(item):
            return None
        kind = item["type"]
        if item.get("id") is not None and not self._id(item["id"]):
            return None
        if kind == "message" and item.get("role") != "assistant":
            return None
        if kind == "message" and not isinstance(item.get("content"), list):
            return None
        if kind == "reasoning" and item.get("encrypted_content") not in (None, ""):
            return None  # Ordinary visible output never grants opaque replay.
        if item.get("status") not in (None, "in_progress", "completed", "incomplete"):
            return None
        result = {}
        for category in ("content", "summary"):
            parts = item.get(category, [])
            if parts is None and kind == "reasoning" and category == "content":
                parts = []
            if not isinstance(parts, list) or len(parts) > self.max_parts:
                return None
            if category == "summary" and kind == "message" and parts:
                return None
            expected = (
                "summary_text"
                if category == "summary"
                else ("output_text" if kind == "message" else "reasoning_text")
            )
            for index, part in enumerate(parts):
                if not isinstance(part, Mapping) or part.get("type") != expected:
                    return None
                if _TOOL_AUTHORITY_FIELDS.intersection(part):
                    return None
                if not self._text(part.get("text")):
                    return None
                result[category, index] = (expected, part["text"])
        return result

    def _progress(self, payload, event_type):
        if event_type == "response.created":
            if self.created:
                return False
            self.created = True
        elif not self.created:
            return False
        response = payload.get("response")
        if response is None:
            return True  # Preserve the existing minimal/delta-only wire.
        if not isinstance(response, Mapping):
            return False
        if response.get("object") not in (None, "response") or response.get("error") is not None:
            return False
        if response.get("status") not in (None, "queued", "in_progress"):
            return False
        if response.get("output", []) != []:
            return False
        identity = response.get("id")
        if identity is not None:
            if not self._id(identity) or self.response_id not in (None, identity):
                return False
            self.response_id = identity
        return True

    def _item(self, payload, event_type):
        item = payload.get("item")
        shape = self._shape(item)
        if shape is None or not self._id(item.get("id")):
            return False
        identity = item["id"]
        state = self.items.get(identity)
        if "output_index" in payload or self.require_output_indices:
            index = payload.get("output_index")
        else:
            # Sparse producers omit this field. Added order uniquely fixes
            # its position; a closure must resolve an already registered ID.
            # This is validation state only: the original wire is untouched.
            index = len(self.items) if event_type.endswith(".added") else (
                state.index if state is not None else None
            )
        if not self._index(index) or not self.created:
            return False
        if event_type == "response.output_item.added":
            if (
                self.legacy_deltas
                or identity in self.items
                or len(self.items) >= self.max_items
                or index != len(self.items)
                or shape
                or item.get("status") not in (None, "in_progress")
            ):
                return False
            self.items[identity] = _Item(index, item["type"])
            return True
        if (
            state is None
            or state.closed
            or state.index != index
            or state.kind != item["type"]
            or item.get("status") not in (None, "completed", "incomplete")
        ):
            return False
        if item.get("status") != "incomplete" and any(
            not part.closed and part.explicit_boundary for part in state.parts.values()
        ):
            return False
        if shape != {key: (p.kind, p.text) for key, p in state.parts.items()}:
            return False
        # With no explicit part-added boundary, item.done supplies the
        # closure only after its full text agrees with accumulated deltas.
        for part in state.parts.values():
            if not part.explicit_boundary:
                part.closed = part.text_done = True
        state.closed = True
        state.final_status = item.get("status")
        return True

    def _part(self, payload, event_type):
        identity = payload.get("item_id")
        if not self._id(identity):
            return False
        state = self.items.get(identity)
        if state is None or state.closed:
            return False
        if ("output_index" in payload or self.require_output_indices) and (
            not self._index(payload.get("output_index"))
            or payload["output_index"] != state.index
        ):
            return False
        summary = event_type.startswith("response.reasoning_summary_")
        category = "summary" if summary else "content"
        index_field = "summary_index" if summary else "content_index"
        if index_field in payload:
            index = payload[index_field]
        elif event_type.endswith(".added"):
            index = sum(1 for c, _ in state.parts if c == category)
        else:
            open_parts = [i for (c, i), p in state.parts.items() if c == category and not p.closed]
            if len(open_parts) == 1:
                index = open_parts[0]
            elif not open_parts and not any(c == category for c, _ in state.parts) and (
                event_type.endswith(".delta")
            ):
                index = 0
            else:
                return False  # Never guess between multiple open parts.
        if not self._index(index):
            return False
        expected = (
            "summary_text"
            if summary
            else ("output_text" if state.kind == "message" else "reasoning_text")
        )
        if summary and state.kind != "reasoning":
            return False
        if (event_type.startswith("response.output_text.") and state.kind != "message") or (
            event_type.startswith("response.reasoning") and state.kind != "reasoning"
        ):
            return False
        key = (category, index)
        part = state.parts.get(key)
        boundary = "_part." in event_type
        if boundary:
            value = payload.get("part")
            if not isinstance(value, Mapping) or value.get("type") != expected:
                return False
            text = value.get("text")
        else:
            text = payload.get("delta" if event_type.endswith(".delta") else "text")
        if not self._text(text, self.max_delta_bytes if event_type.endswith(".delta") else None):
            return False
        if event_type.endswith(".added"):
            if part is not None or len(state.parts) >= self.max_parts:
                return False
            if index != sum(1 for c, _ in state.parts if c == category):
                return False
            if self.text_bytes + len(text.encode("utf-8")) > self.max_text_bytes:
                return False
            self.text_bytes += len(text.encode("utf-8"))
            state.parts[key] = _Part(expected, text)
            return True
        if part is None and event_type.endswith(".delta"):
            if len(state.parts) >= self.max_parts or index != sum(
                1 for c, _ in state.parts if c == category
            ):
                return False
            part = _Part(expected, "", explicit_boundary=False)
            state.parts[key] = part
        if part is None or part.closed:
            return False
        if event_type.endswith(".delta"):
            size = len(text.encode("utf-8"))
            if part.text_done or self.text_bytes + size > self.max_text_bytes:
                return False
            self.text_bytes += size
            part.text += text
            return True
        if text != part.text or (not boundary and part.text_done):
            return False
        part.text_done = True
        part.closed = boundary
        return True

    def validate_terminal(self, payload, *, incomplete=False):
        response = payload.get("response")
        if self.terminal or not isinstance(response, Mapping):
            return False
        if response.get("object") not in (None, "response"):
            return False
        identity = response.get("id")
        if identity is not None and (
            not self._id(identity) or self.response_id not in (None, identity)
        ):
            return False
        if response.get("status") not in (("incomplete",) if incomplete else (None, "completed")):
            return False
        if response.get("error") is not None:
            return False
        output = response.get("output", [])
        if not isinstance(output, list) or len(output) > self.max_items:
            return False
        shapes = [self._shape(item) for item in output]
        if any(shape is None for shape in shapes):
            return False
        if any(
            item.get("status")
            not in ((None, "completed", "incomplete") if incomplete else (None, "completed"))
            for item in output
        ):
            return False
        if self.items:
            ordered = sorted(self.items.items(), key=lambda pair: pair[1].index)
            if len(output) != len(ordered):
                return False
            for item, shape, (identity, state) in zip(output, shapes, ordered):
                if item.get("id") != identity or item["type"] != state.kind:
                    return False
                if not incomplete and not state.closed:
                    return False
                if state.final_status is not None and item.get("status") != state.final_status:
                    return False
                if shape != {key: (p.kind, p.text) for key, p in state.parts.items()}:
                    return False
        self.terminal = True
        return True

    def validate(self, payload) -> bool:
        if self.terminal or not isinstance(payload, Mapping):
            return False
        try:
            if (
                len(json.dumps(payload, ensure_ascii=True, allow_nan=False).encode())
                > self.max_text_bytes * 4
            ):
                return False
        except (TypeError, ValueError, UnicodeError, RecursionError):
            return False
        sequence = payload.get("sequence_number")
        if "sequence_number" in payload and (
            not self._index(sequence)
            or (self.last_sequence is not None and sequence <= self.last_sequence)
        ):
            return False
        event_type = payload.get("type")
        if not isinstance(event_type, str):
            return False
        if event_type in {"response.created", "response.in_progress"}:
            valid = self._progress(payload, event_type)
        elif event_type in {"response.output_item.added", "response.output_item.done"}:
            valid = self._item(payload, event_type)
        elif event_type in {
            "response.content_part.added",
            "response.content_part.done",
            "response.reasoning_part.added",
            "response.reasoning_part.done",
            "response.reasoning_summary_part.added",
            "response.reasoning_summary_part.done",
            "response.output_text.delta",
            "response.output_text.done",
            "response.reasoning_text.delta",
            "response.reasoning_text.done",
            "response.reasoning_summary_text.delta",
            "response.reasoning_summary_text.done",
        }:
            if event_type == "response.output_text.delta" and not self.items:
                delta = payload.get("delta")
                valid = self._text(delta, self.max_delta_bytes)
                if valid:
                    size = len(delta.encode("utf-8"))
                    valid = self.text_bytes + size <= self.max_text_bytes
                    if valid:
                        self.text_bytes += size
                        self.legacy_deltas = True
            else:
                valid = self._part(payload, event_type)
        elif event_type in {"response.completed", "response.incomplete"}:
            response = payload.get("response")
            output_limited = (
                isinstance(response, Mapping)
                and response.get("status") == "incomplete"
                and response.get("incomplete_details") == {"reason": "max_output_tokens"}
            )
            # The event spelling does not override the provider's actual
            # completion status. Both standard and vLLM terminals retain
            # their original bytes and require the same usage-backed checks.
            valid = (event_type == "response.completed" or output_limited) and (
                self.validate_terminal(payload, incomplete=output_limited)
            )
        else:
            valid = False
        if valid and sequence is not None:
            self.last_sequence = sequence
        return valid
