"""The pinned table of measured T per angle for the `direct` synthesis method (certified Ross-Selinger words).

`direct` synthesises every rotation as its own certified Ross-Selinger word (pygridsynth 2.0) instead of charging the
board formula 3.075 log2(1/eps) + 0.86. Its price is the MEASURED mean T of such words over uniform generic turns at the
run's per-site error target, read from a table built offline once (it is not re-sampled per submission):

  * population: turn r / (2^521 - 1), r from an index-addressed SHA-512 stream (salt `f5-synthesis-table-v1`), so every
    turn is non-dyadic and the draws are reproducible without a seed;
  * every draw a certified word, its unnormalized diamond distance at or below the grid point's eps (an interval
    certificate independent of the search); an uncertified draw fails the build;
  * per grid point (log2(1/eps) in quarter-bit steps): n, mean, sd, the CLT and empirical-Bernstein 95% half-widths,
    upper = mean + max(CLT, EB); each cell drawn in rounds of 500 until max(CLT, EB) <= 0.1 T or 40,000 draws.

The ranked rate is `upper` at the NEXT FINER grid point (the largest grid eps at or below eps_dia = 2 eps, with eps the
base projection's operator-norm tolerance per rotation), so the certified target is at most eps_dia and the run's error
ledger is unchanged. The table carries only the `direct` columns; it was built beside fallback and mixed fallback, which
are priced by the engine's KLMPP laws instead (`fallback_overlay`).

`data/synthesis/pin.json` names the file, its sha256, the builder's own digest of the table as built, and the two
transformations applied to it (the builder's workstation path replaced by a placeholder; the other methods' columns
dropped). The table is final: two builds of the same builder, salt and stopping rule, 12-44 bits and 44.25-56 bits,
merged without overlap or gap (`parts`; `scripts/synthesis_table_swap.py` checks and merges them).
FAIL CLOSED: a table that is not the pinned one, or a target finer than its finest point, is refused by name.
"""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

DATA = Path(__file__).parent / "data" / "synthesis"
PIN = DATA / "pin.json"
PIN_SCHEMA = "forshor.synthesis-table-pin/v1"
TABLE_SCHEMA = "forshor.f5-synthesis-table/v1"
METHOD = "direct"
KIND = "measured mean T per angle, upper 95%"
KIND_BOUND = "certified bound per angle, from the binary receipt"


class TableRefused(ValueError):
    """The table is not the pinned one, or it cannot price the asked target; the message starts with its class."""


def need(condition, cls: str, why: str) -> None:
    if not condition:
        raise TableRefused(f"{cls}: {why}")


def body_sha256(table: Mapping[str, Any]) -> str:
    """The builder's digest: sha256 of the sorted, indent-1 JSON of the table without `sha256` (and without the
    loader's own `_` keys)."""
    body = {k: v for k, v in table.items() if k != "sha256" and not k.startswith("_")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, indent=1).encode()).hexdigest()


def monotonicity_breaches(table: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Adjacent points where the finer point's upper end lies below the coarser point's lower end (the builder's rule)."""
    pts = sorted(table["points"], key=lambda p: Fraction(p["eps"]), reverse=True)
    out = []
    for a, b in zip(pts, pts[1:]):
        for m, ra in a["methods"].items():
            rb = b["methods"].get(m)
            if rb is not None and rb["upper"] < ra["mean"] - max(ra.get("clt", 0.0), ra.get("eb", 0.0)):
                out.append({"method": m, "coarse_eps": a["eps"], "fine_eps": b["eps"]})
    return out


_TABLES: Dict[str, Dict[str, Any]] = {}


def load_pin(path: Path = PIN) -> Dict[str, Any]:
    pin = json.loads(Path(path).read_text())
    need(isinstance(pin, dict) and pin.get("schema") == PIN_SCHEMA and isinstance(pin.get("table"), str)
         and isinstance(pin.get("provisional"), bool), "R:synthesis-table", f"{path} is not a {PIN_SCHEMA} pin")
    return pin


def load_table(pin_path: Path = PIN) -> Dict[str, Any]:
    """The pinned table, checked: the file's sha256 and the stored body's digest are the pin's, the builder's digest of
    the table as built is the one the pin names, the columns are the `direct` ones only, and there is no monotonicity
    breach. The result carries `_pin` for the record."""
    pin = load_pin(pin_path)
    path = Path(pin_path).parent / pin["table"]
    raw = path.read_bytes()
    key = hashlib.sha256(raw).hexdigest()
    if key in _TABLES:
        return _TABLES[key]
    need(key == pin.get("fileSha256"), "R:synthesis-table", f"{path.name} has sha256 {key}, not the pinned one")
    table = json.loads(raw)
    need(table.get("schema") == TABLE_SCHEMA, "R:synthesis-table", f"{path.name} is not a {TABLE_SCHEMA} table")
    need(table.get("sha256") == pin.get("tableSha256"), "R:synthesis-table",
         f"{path.name} names the build digest {table.get('sha256')}, not the pinned {pin.get('tableSha256')}")
    need(body_sha256(table) == pin.get("storedSha256"), "R:synthesis-table",
         f"{path.name}'s body digest is not the pinned {pin.get('storedSha256')}")
    need(all(set(p["methods"]) == {METHOD} for p in table["points"]), "R:synthesis-table",
         f"{path.name} carries columns other than {METHOD!r}")
    need(table.get("monotonicity_breaches") == [] and monotonicity_breaches(table) == [], "R:synthesis-table",
         f"{path.name} has monotonicity breaches")
    table = dict(table, _pin=pin, _fileSha256=key)
    _TABLES[key] = table
    return table


def table_point(table: Mapping[str, Any], eps_dia) -> Tuple[Fraction, Dict[str, Any]]:
    """(grid eps, row) the table prices `eps_dia` with: the next finer point, the largest grid eps <= eps_dia."""
    eps_dia = Fraction(eps_dia)
    best = None
    for p in table["points"]:
        pe = Fraction(p["eps"])
        if pe <= eps_dia and (best is None or pe > best[0]):
            best = (pe, p)
    need(best is not None, "R:synthesis-table",
         f"eps_dia {float(eps_dia):.4e} is finer than the direct table's finest point")
    return best[0], best[1]["methods"][METHOD]


def receipt_price(receipt: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The binary receipt's `rotation_price` for a rotation finer than the table: its price per rotation, the digit
    `k` it was derived from and the digest of the table it was read beside. Anything else is `direct_below_floor`: the
    bound lives in the binary alone, so a rotation it did not price is not priced here."""
    price = (receipt or {}).get("rotation_price")
    if not isinstance(price, Mapping) or price.get("t_per_rotation") in (None, ""):
        raise TableRefused(
            "direct_below_floor: no priced binary receipt for a rotation finer than the table "
            "(per-rotation precision is finer than the live table or the 1e-60 floor). "
            "Fix: raise delta or use fallback or mixed_fallback.")
    rate = Fraction(str(price["t_per_rotation"]))
    need(rate > 0, "direct_below_floor", f"the receipt names a non-positive price {price['t_per_rotation']!r}")
    return {"rate": float(rate), "k": price.get("k"), "basis": price.get("basis"),
            "tableSha256": price.get("rotation_table_sha256") or (receipt or {}).get("rotation_table_sha256")}


def direct(eps_op, receipt: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """The `direct` rate and the statistics it is read from, at operator-norm tolerance `eps_op` per rotation. A
    target finer than the table is priced from the binary `receipt` (`rotation_price`), or refused as
    `direct_below_floor`."""
    table = load_table()
    eps_dia = 2 * Fraction(eps_op)
    pin = table["_pin"]
    try:
        grid, row = table_point(table, eps_dia)
    except TableRefused:
        price = receipt_price(receipt)
        return {"kind": KIND_BOUND, "rate": price["rate"], "n": 1, "mean": price["rate"], "sd": 0.0, "clt": 0.0,
                "eb": 0.0, "upper": price["rate"], "epsDia": str(eps_dia), "basis": price["basis"], "k": price["k"],
                "receiptTableSha256": price["tableSha256"], "table_sha256": table["sha256"],
                "tableFileSha256": table["_fileSha256"], "provisional": bool(pin["provisional"])}
    return {"kind": KIND, "rate": float(row["upper"]), "n": int(row["n"]), "mean": float(row["mean"]),
            "sd": float(row["sd"]), "clt": float(row["clt"]), "eb": float(row["eb"]), "upper": float(row["upper"]),
            "epsDia": str(eps_dia), "gridEps": str(grid), "table_sha256": table["sha256"],
            "tableFileSha256": table["_fileSha256"], "provisional": bool(pin["provisional"])}
