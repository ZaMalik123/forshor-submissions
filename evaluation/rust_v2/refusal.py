"""Python mirror of ForShor-Rust's `refusal_object` (`RefusalObject`)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

VALID_CLASSES = frozenset({"rule", "limit", "fault", "wait"})


@dataclass(frozen=True)
class Refusal:
    code: str
    klass: str
    rule_id: str
    message: str
    fix: str
    facts: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.klass not in VALID_CLASSES:
            raise ValueError(f"invalid refusal class {self.klass!r} (expected one of {sorted(VALID_CLASSES)})")
        if not isinstance(self.code, str) or not self.code:
            raise ValueError("refusal code must be a non-empty string")
        if not isinstance(self.rule_id, str) or not self.rule_id:
            raise ValueError("refusal rule_id must be a non-empty string")
        if not isinstance(self.message, str) or not self.message:
            raise ValueError("refusal message must be a non-empty string")
        if not isinstance(self.fix, str) or not self.fix:
            raise ValueError("refusal fix must be a non-empty string")
        if self.facts is not None and not isinstance(self.facts, dict):
            raise ValueError("refusal facts must be a dict or None")

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "class": self.klass,
            "rule_id": self.rule_id,
            "message": self.message,
            "fix": self.fix,
        }
        if self.facts is not None:
            out["facts"] = dict(self.facts)
        return out

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Refusal":
        if not isinstance(d, dict):
            raise ValueError("refusal object must be a dict")
        facts = d.get("facts")
        return cls(
            code=str(d["code"]),
            klass=str(d["class"]),
            rule_id=str(d.get("rule_id") or d["code"]),
            message=str(d["message"]),
            fix=str(d["fix"]),
            facts=dict(facts) if isinstance(facts, dict) else None,
        )
