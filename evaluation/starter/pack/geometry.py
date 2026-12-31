"""Shared geometry, big-int limits, and width caps derived from `rules_v1.json` and the `forshor` binary."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
RULES_PATH = HERE / "rules_v1.json"

PRIMARY_N: int = 2048
MIN_N: int = 128
MAX_N: int = 16384
WORK_EXTRA: int = 299
SCRATCH_EXTRA: int = 302
PRIMARY_WORK: int = PRIMARY_N + WORK_EXTRA
PRIMARY_SCRATCH: int = 2 * PRIMARY_N + SCRATCH_EXTRA
LEGACY_BOARD_ROUNDS: int = 4095
TOP_BOARD_ROUNDS: int = 4096
PRODUCT_ARITY: dict[str, int] = {"pp": 2, "ptp": 3}

_RULES_CACHE: dict[str, dict[str, Any]] | None = None
_GEOMETRY_CACHE: dict[tuple[str, int], dict[str, Any]] = {}


def enable_big_ints() -> None:
    """Allow decimal integer strings of arbitrary length (`sys.set_int_max_str_digits(0)`)."""
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)


enable_big_ints()


def _load_rules(path: Path | None = None) -> dict[str, dict[str, Any]]:
    global _RULES_CACHE
    if path is None and _RULES_CACHE is not None:
        return _RULES_CACHE
    target = (path or RULES_PATH).resolve()
    raw = json.loads(target.read_text(encoding="utf-8"))
    if raw.get("schema") != "forshor.rules/v1" or not isinstance(raw.get("rules"), list):
        raise ValueError(f"{target}: not a forshor.rules/v1 document")
    table = {str(r["id"]): r for r in raw["rules"]}
    if path is None:
        _RULES_CACHE = table
    return table


def refusal_for(rule_id: str, **facts: Any) -> dict[str, Any]:
    """Return a canonical `refusal_object` dictionary for `rule_id` from `rules_v1.json`."""
    table = _load_rules()
    if rule_id in table:
        r = table[rule_id]
        out: dict[str, Any] = {
            "code": rule_id,
            "class": str(r["class"]),
            "rule_id": rule_id,
            "message": str(r["message"]),
            "fix": str(r["fix"]),
        }
        if facts:
            out["facts"] = dict(facts)
        return out
    out = {
        "code": rule_id,
        "class": "rule",
        "rule_id": rule_id,
        "message": f"The request violated rule {rule_id}.",
        "fix": f"Satisfy the contract for {rule_id}.",
    }
    if facts:
        out["facts"] = dict(facts)
    return out


class WidthRefused(ValueError):
    """Raised when a width `n` is outside `[MIN_N, MAX_N]` or fails canonical `widths_n` checks."""

    def __init__(self, refusal: dict[str, Any]) -> None:
        self.refusal = dict(refusal)
        super().__init__(f"{self.refusal['code']}: {self.refusal['message']} {self.refusal['fix']}")


def limit(rule_id: str) -> int:
    """Return the integer value of a `class: "limit"` row in `rules_v1.json`."""
    table = _load_rules()
    key = rule_id if rule_id in table else rule_id.lower()
    if key not in table:
        raise KeyError(rule_id)
    row = table[key]
    if row.get("class") != "limit" or "value" not in row:
        raise ValueError(f"{rule_id}: not a limit row with a value in rules_v1.json")
    return int(row["value"])


def _is_exec_file(p: Path | None) -> bool:
    return p is not None and Path(p).is_file() and os.access(p, os.X_OK)


def _default_binary() -> Path | None:
    for var in ("FORSHOR_RUST_BIN", "FORSHOR_BIN", "FORSHOR_RUST_TEST_BIN"):
        raw = os.environ.get(var, "").strip()
        if raw and _is_exec_file(Path(raw)):
            return Path(raw)
    return None


def check_n(n: Any) -> int:
    """Validate that `n` is an integer in `[MIN_N, MAX_N]`, raising `WidthRefused` otherwise."""
    if type(n) is not int or not (MIN_N <= n <= MAX_N):
        raise WidthRefused(refusal_for("width_out_of_range"))
    return n


def geometry(n: int, *, binary: Path | None = None) -> dict[str, Any]:
    """Return the order-finding geometry for bit width `n` (`{"board": "geometry", "n": n}`).

    Raises `WidthRefused` with the `width_out_of_range` refusal object when `n` is outside `[128, 16384]`.
    """
    check_n(n)
    bin_path = Path(binary) if _is_exec_file(binary) else _default_binary()
    if bin_path is not None:
        key = (str(bin_path.resolve()), n)
        if key in _GEOMETRY_CACHE:
            return dict(_GEOMETRY_CACHE[key])
        req = json.dumps({"board": "geometry", "n": n}, separators=(",", ":")) + "\n"
        proc = subprocess.run(
            [str(bin_path), "--clean"],
            input=req.encode("utf-8"),
            capture_output=True,
            timeout=15,
            check=False,
        )
        line = proc.stdout.decode("utf-8", errors="replace").strip().splitlines()
        reply = json.loads(line[-1]) if line else {}
        if reply.get("ok") is False:
            ref_obj = reply.get("refusal_object") or refusal_for("width_out_of_range")
            raise WidthRefused(ref_obj)
        if "n" in reply:
            doc = {
                "n": int(reply["n"]),
                "data": int(reply["data"]),
                "work": int(reply["work"]),
                "scratch": int(reply["scratch"]),
                "exponent_bits": int(reply["exponent_bits"]),
                "rounds": int(reply["rounds"]),
                "geometry_instance": bool(reply.get("geometry_instance", True)),
            }
            _GEOMETRY_CACHE[key] = doc
            return dict(doc)
        # Fallback if binary is a stub that only supports --version
        vproc = subprocess.run([str(bin_path), "--version"], capture_output=True, timeout=5, check=False)
        vline = vproc.stdout.decode("utf-8", errors="replace").strip().splitlines()
        vdoc = json.loads(vline[-1]) if vline and vline[-1].startswith("{") else {}
        ver = str(vdoc.get("version", ""))
        is_legacy = ver.startswith("1.0.") or ver == "1.1.0"
        doc = {
            "n": n,
            "data": n,
            "work": n + WORK_EXTRA,
            "scratch": 2 * n + SCRATCH_EXTRA,
            "exponent_bits": 2 * n,
            "rounds": LEGACY_BOARD_ROUNDS if (n == PRIMARY_N and is_legacy) else 2 * n,
            "geometry_instance": True,
        }
        _GEOMETRY_CACHE[key] = doc
        return dict(doc)
    return {
        "n": n,
        "data": n,
        "work": n + WORK_EXTRA,
        "scratch": 2 * n + SCRATCH_EXTRA,
        "exponent_bits": 2 * n,
        "rounds": TOP_BOARD_ROUNDS if n == PRIMARY_N else 2 * n,
        "geometry_instance": True,
    }


def board_sizes(
    binary: Path | tuple[int, int, int] | None = None,
    *,
    binary_version: tuple[int, int, int] | None = None,
) -> list[dict[str, int]]:
    """Return `[{"n", "work", "rounds"}]` for the primary board instance (`PRIMARY_N = 2048`)."""
    if isinstance(binary, tuple):
        binary_version = binary
        binary = None
    if binary_version is not None:
        r = LEGACY_BOARD_ROUNDS if binary_version < (1, 1, 1) else TOP_BOARD_ROUNDS
        return [{"n": PRIMARY_N, "work": PRIMARY_WORK, "rounds": r}]
    if _is_exec_file(binary):
        g = geometry(PRIMARY_N, binary=Path(binary))
        return [{"n": int(g["n"]), "work": int(g["work"]), "rounds": int(g["rounds"])}]
    return [{"n": PRIMARY_N, "work": PRIMARY_WORK, "rounds": TOP_BOARD_ROUNDS}]


def sizes_for_n(n: int, *, binary: Path | None = None) -> list[dict[str, int]]:
    """Return `[{"n", "work", "rounds"}]` of `geometry(n)`."""
    g = geometry(n, binary=binary)
    return [{"n": int(g["n"]), "work": int(g["work"]), "rounds": int(g["rounds"])}]


def sizes_are_board(
    sizes: Any,
    *,
    binary: Path | None = None,
    binary_version: tuple[int, int, int] | None = None,
    allow_legacy_v110: bool = False,
) -> bool:
    """True when `sizes` names the primary 2048-bit board instance."""
    if not isinstance(sizes, list) or len(sizes) != 1 or not isinstance(sizes[0], dict):
        return False
    s = sizes[0]
    if set(s.keys()) != {"n", "work", "rounds"}:
        return False
    if any(type(s[k]) is not int for k in ("n", "work", "rounds")):
        return False
    if s["n"] != PRIMARY_N or s["work"] != PRIMARY_WORK:
        return False
    if binary_version is not None:
        want_r = LEGACY_BOARD_ROUNDS if binary_version < (1, 1, 1) else TOP_BOARD_ROUNDS
        return s["rounds"] == want_r
    if _is_exec_file(binary):
        want_r = int(geometry(PRIMARY_N, binary=Path(binary))["rounds"])
        return s["rounds"] in (want_r, TOP_BOARD_ROUNDS) or (allow_legacy_v110 and s["rounds"] == LEGACY_BOARD_ROUNDS)
    if allow_legacy_v110:
        return s["rounds"] in (LEGACY_BOARD_ROUNDS, TOP_BOARD_ROUNDS)
    return s["rounds"] == TOP_BOARD_ROUNDS


def sizes_match_n(sizes: Any, n: int, *, binary: Path | None = None) -> bool:
    """True when `sizes` equals `sizes_for_n(n)`."""
    if not isinstance(sizes, list) or len(sizes) != 1 or not isinstance(sizes[0], dict):
        return False
    s = sizes[0]
    if set(s.keys()) != {"n", "work", "rounds"}:
        return False
    if any(type(s[k]) is not int for k in ("n", "work", "rounds")):
        return False
    if n == PRIMARY_N:
        return sizes_are_board(sizes, binary=binary, allow_legacy_v110=True)
    g = geometry(n, binary=binary)
    return s["n"] == n and s["work"] == int(g["work"]) and s["rounds"] == int(g["rounds"])


def af_walk_qubits(board: str, n: int = PRIMARY_N) -> int:
    """Return the ancilla-free walk's operand register qubits (`2*n` for `pp`, `3*n` for `ptp`)."""
    if board not in PRODUCT_ARITY:
        raise ValueError(f"af_walk_qubits requires board in {tuple(PRODUCT_ARITY)}, got {board!r}")
    return PRODUCT_ARITY[board] * n


def validate_widths_n(val: Any, where: str = "widths_n") -> list[int]:
    """Validate optional `widths_n: list[int]` (sorted, unique, in `[128, 16384]`, excluding `PRIMARY_N`)."""
    if not isinstance(val, list) or not (1 <= len(val) <= 16):
        raise WidthRefused({
            "code": "widths_n_invalid",
            "class": "rule",
            "rule_id": "widths_n_invalid",
            "message": f"{where} must be a non-empty list of at most 16 integers.",
            "fix": f"Set {where} to a sorted list of unique integers in [128, 16384] excluding {PRIMARY_N}, or omit it.",
        })
    out: list[int] = []
    for idx, item in enumerate(val):
        if type(item) is not int:
            raise WidthRefused({
                "code": "widths_n_invalid",
                "class": "rule",
                "rule_id": "widths_n_invalid",
                "message": f"{where}[{idx}] must be an integer.",
                "fix": f"Write every entry of {where} as a JSON integer in [128, 16384] excluding {PRIMARY_N}.",
            })
        if not (MIN_N <= item <= MAX_N):
            raise WidthRefused(refusal_for("width_out_of_range"))
        if item == PRIMARY_N:
            raise WidthRefused({
                "code": "widths_n_primary",
                "class": "rule",
                "rule_id": "widths_n_primary",
                "message": f"{where} may not contain the primary board width {PRIMARY_N}.",
                "fix": f"Remove {PRIMARY_N} from {where}; the primary board width is always evaluated.",
            })
        out.append(item)
    if out != sorted(set(out)):
        raise WidthRefused({
            "code": "widths_n_not_canonical",
            "class": "rule",
            "rule_id": "widths_n_not_canonical",
            "message": f"{where} must be strictly sorted in ascending order with no duplicates.",
            "fix": f"Sort {where} in ascending order and remove duplicate widths.",
        })
    return out
