"""Load the vendored `rules_v1.json` rule table and format refusal sentences and objects."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from refusal import Refusal

HERE = Path(__file__).resolve().parent
RULES_PATH = HERE / "rules_v1.json"
_SLOT_RE = re.compile(r"\{([a-z_]+)\}")


def _fill(text: str, values: dict[str, Any]) -> str:
    return _SLOT_RE.sub(lambda m: str(values.get(m.group(1), "(unnamed)")), text)

_CACHE: tuple[Path, dict[str, dict[str, Any]]] | None = None


def load(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return `{id: rule_row}` from `rules_v1.json`."""
    global _CACHE
    target = (path or RULES_PATH).resolve()
    if _CACHE is not None and _CACHE[0] == target:
        return _CACHE[1]
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema") != "forshor.rules/v1" or not isinstance(raw.get("rules"), list):
        raise ValueError(f"{target}: not a forshor.rules/v1 document")
    table: dict[str, dict[str, Any]] = {}
    for row in raw["rules"]:
        rid = row["id"]
        table[rid] = row
    if path is None:
        _CACHE = (target, table)
    return table


def rule(rule_id: str, *, path: Path | None = None) -> dict[str, Any]:
    """Return the rule row for `rule_id`; raises `KeyError` if unregistered."""
    table = load(path)
    if rule_id not in table:
        raise KeyError(rule_id)
    return table[rule_id]


def message(rule_id: str, *, path: Path | None = None) -> str:
    """Return the participant sentence (`message + " " + fix`) for `rule_id`; raises `KeyError` if unregistered."""
    r = rule(rule_id, path=path)
    return f"{r['message']} {r['fix']}"


def refusal(rule_id: str, *, path: Path | None = None, **facts: Any) -> Refusal:
    """Return the `Refusal` object for `rule_id` (with optional `facts`); raises `KeyError` if unregistered."""
    r = rule(rule_id, path=path)
    msg = _fill(str(r["message"]), facts) if facts else str(r["message"])
    fix = _fill(str(r["fix"]), facts) if facts else str(r["fix"])
    return Refusal(
        code=rule_id,
        klass=str(r["class"]),
        rule_id=rule_id,
        message=msg,
        fix=fix,
        facts=dict(facts) if facts else None,
    )


def pp_rule_refusal(suffix: str, *, path: Path | None = None, **facts: Any) -> Refusal:
    """Return the `Refusal` object for the PhaseProduct input rule `suffix` from `rules_v1.json`."""
    return refusal("R:pp-" + suffix, path=path, **facts)
