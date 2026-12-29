"""PhaseProduct program identity via the pinned `forshor program-digest` mode."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any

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
    return {
        "digest": str(reply["digest"]),
        "pp_input": reply["pp_input"],
    }


def entry_program(policy: dict[str, Any], *, binary: Path | str | None = None, timeout: int = 60) -> str:
    """Return the 64-hex program digest of `policy` from `forshor program-digest`."""
    return program_digest(policy, binary=binary, timeout=timeout)["digest"]
