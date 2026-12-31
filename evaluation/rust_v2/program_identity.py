"""PhaseProduct program identity via the pinned `forshor program-digest` mode."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Any

import geometry

HERE = Path(__file__).resolve().parent


def _resolve_binary(binary: Path | str | None = None) -> Path:
    if binary is not None:
        return Path(binary)
    for var in ("FORSHOR_RUST_BIN", "FORSHOR_BIN", "FORSHOR_RUST_TEST_BIN"):
        val = os.environ.get(var, "").strip()
        if val:
            return Path(val)
    raise RuntimeError("no forshor binary specified (pass binary=... or set FORSHOR_RUST_BIN)")


_SUBMISSION_KEYS = frozenset({
    "board",
    "head",
    "request",
    "submitted",
    "phaseProductEntry",
    "experiment",
    "power_order",
    "delta",
})


def _prepare_policy(policy: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(policy, dict):
        return policy
    if policy.get("board") in ("pp", "full"):
        return {k: v for k, v in policy.items() if k in _SUBMISSION_KEYS}
    return {k: v for k, v in policy.items() if k != "schema"}


def _fold_width_scope(base_digest: str, policy: dict[str, Any]) -> str:
    if not isinstance(policy, dict):
        return base_digest
    widths_n: list[int] | None = None
    if policy.get("widths_n") is not None:
        widths_n = geometry.validate_widths_n(policy.get("widths_n"))
    sizes_n: int | None = None
    raw_sizes = policy.get("sizes")
    if isinstance(raw_sizes, list) and len(raw_sizes) == 1 and isinstance(raw_sizes[0], dict):
        sn = raw_sizes[0].get("n")
        if isinstance(sn, int) and not isinstance(sn, bool):
            geometry.check_n(sn)
            if sn != geometry.PRIMARY_N:
                sizes_n = sn
    if widths_n is None and sizes_n is None:
        return base_digest
    scoped = {
        "base_digest": base_digest,
        "n": sizes_n,
        "widths_n": widths_n,
    }
    raw = json.dumps(scoped, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def program_digest(policy: dict[str, Any], *, binary: Path | str | None = None, timeout: int = 60) -> dict[str, Any]:
    """Run `forshor program-digest` on `policy` and return `{"digest": ..., "pp_input": ...}`."""
    bin_path = _resolve_binary(binary)
    payload = (json.dumps(_prepare_policy(policy), sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    proc = subprocess.run(
        [str(bin_path), "program-digest"],
        input=payload,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    try:
        reply = json.loads(proc.stdout.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"forshor program-digest failed (rc={proc.returncode}): {proc.stderr.decode('utf-8', errors='replace')[:400]}") from exc
    if reply.get("ok") is False or "digest" not in reply:
        reason = reply.get("reason") or "program_digest_refused"
        raise ValueError(f"{reason}: program-digest refused policy")
    digest = _fold_width_scope(str(reply["digest"]), policy)
    return {
        "digest": digest,
        "pp_input": reply["pp_input"],
    }


def entry_program(policy: dict[str, Any], *, binary: Path | str | None = None, timeout: int = 60) -> str:
    """Return the 64-hex program digest of `policy` from `forshor program-digest`."""
    return program_digest(policy, binary=binary, timeout=timeout)["digest"]
