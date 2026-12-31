"""Shared geometry, big-int limits, and width caps derived from `rules_v1.json` and the `forshor` binary."""
from __future__ import annotations

import json
import math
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

_PINNED_MODULUS_2048_HEX = (
    "9d07bee21f9556cc2f65685c896c833c653dd8ac68daaab5853b54bf62e92cfb"
    "22f65a2a989b5427d7af795a40cba79e4539567cc010e3505e0b0c8ebbc967ea"
    "e5e507739c1b22467f8525138aa97cd11273714b1bcd311a4df3c63d6eb0e5f7"
    "f775d2541d70f52c55beda6d11057c8d75116b5ad29503b9270e159039430dff"
    "546cf9f6fa33e4698b4b7ef9313cdfec29caae7a8d165eb03bdda329ea985a9c"
    "47ca4b8eb03e7b7c3d68799ec6f98f7651f8d501c9327208e95229cd0863604a"
    "4ce866c4d447fb9b5f3beb5bea23c781e37b48c27b2db088106d178b65c5be69"
    "ead57085a37e0d4c6dc89279211de5b98ee2c9eee8a09a82c74e6093c9a2f51b"
)
_PINNED_BASE_2048_HEX = (
    "448cafb4216627dd0f8d0faefa43d318a85e1a2fd5cde418b2052b0e0f640387"
    "0ca485430b71dfdf6d661b2c1e4ae7ae1c22139122ef21610462725b06858fe0"
    "3450b6b7a8f84bb7a635a281be99bc18ce175155466575453d546bb4b854a038"
    "a082e11930103f444de39aa635af8fb82eed13834c291a64502e603c6ad64ac9"
    "6f35e7f2ef8cc738bcba4e131b17ccaa083de33288625bb3e08b21476dea2002"
    "6dcdda79134194545a522203d4b13ee097c8d50f95af5769ac3067d8fecb8b43"
    "04860ffbc8984fd34eb15893f2b187ce7a7e245b574a0d010e36128421f12d80"
    "2b63f5f10144ac9506b13f3ae520bbcf4b2b564137a2636079ba188077494d7c"
)
PINNED_MODULUS_2048_INT = int(_PINNED_MODULUS_2048_HEX, 16)
PINNED_BASE_2048_INT = int(_PINNED_BASE_2048_HEX, 16)
PINNED_MODULUS_2048_DEC = str(PINNED_MODULUS_2048_INT)
PINNED_BASE_2048_DEC = str(PINNED_BASE_2048_INT)


def board_modulus_dec(n: int = PRIMARY_N) -> str:
    """Return the decimal modulus string for width `n` (pinned instance at 2048; repeated leading bits forced odd elsewhere)."""
    enable_big_ints()
    if n == PRIMARY_N:
        return PINNED_MODULUS_2048_DEC
    value = 0
    have = 0
    while have < n:
        take = min(n - have, PRIMARY_N)
        value = (value << take) | (PINNED_MODULUS_2048_INT >> (PRIMARY_N - take))
        have += take
    return str(value | 1)


def board_base_dec(n: int = PRIMARY_N) -> str:
    """Return the decimal base string for width `n` (pinned base at 2048; repeated leading n-1 bits coprime to modulus elsewhere)."""
    enable_big_ints()
    if n == PRIMARY_N:
        return PINNED_BASE_2048_DEC
    mod_n = int(board_modulus_dec(n))
    target_bits = max(1, n - 1)
    a = 0
    have = 0
    while have < target_bits:
        take = min(target_bits - have, PRIMARY_N)
        a = (a << take) | (PINNED_BASE_2048_INT >> (PRIMARY_N - take))
        have += take
    if a < 2:
        a = 2
    while math.gcd(a, mod_n) != 1:
        a += 1
    return str(a)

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
