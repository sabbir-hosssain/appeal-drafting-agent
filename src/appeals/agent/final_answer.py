"""The model's final answer: requested as a JSON schema for `AppealProposal`, then validated. Nothing is repaired.

A reply that is not exactly one JSON object that validates is `Unusable`: no fence is stripped, no field is added or
dropped, no value is fixed. The caller sends the case to a person with the reason.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from appeals.schema import AppealProposal

# Length and count limits are checked by `AppealProposal` on our side; the request schema leaves them out
# because the API's structured output accepts only part of JSON Schema.
_UNSUPPORTED = ("minLength", "maxLength", "minItems", "maxItems")


class Unusable(BaseModel):
    """The reply could not be read as an `AppealProposal`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reason: str


def _plain(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _plain(v) for k, v in node.items() if k not in _UNSUPPORTED}
    if isinstance(node, list):
        return [_plain(v) for v in node]
    return node


def _output_format() -> dict[str, Any]:
    return {"type": "json_schema", "schema": _plain(AppealProposal.model_json_schema())}


OUTPUT_FORMAT: dict[str, Any] = _output_format()


def parse(text: str | None) -> AppealProposal | Unusable:
    if text is None or not text.strip():
        return Unusable(reason="the model gave no final answer")
    try:
        return AppealProposal.model_validate_json(text)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "answer"
        return Unusable(reason=f"the answer is not a valid proposal ({where}: {first['msg']})")
    except json.JSONDecodeError as exc:  # pydantic reports bad JSON as ValidationError; kept in case that changes
        return Unusable(reason=f"the answer is not JSON: {exc.msg}")
