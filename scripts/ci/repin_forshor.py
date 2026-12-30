#!/usr/bin/env python3
"""Move the operational ForShor pin: `repin_forshor.py --ref SHA --tree SHA --forshor CHECKOUT`.

The Python copies of the pin read `evaluation/policy-trees.json` through `evaluation/forshor_pin.py`; this tool rewrites
what is still a literal beside it, all together:

  * `evaluation/policy-trees.json`: `forshor.ref` and `forshor.tree`;
  * `evaluation/export_v2/readout_overlay.py` and `primitive_overlay.py`: `VERIFIER_PIN` (a literal on purpose: each file's
    sha256 is its pricing rule, and the freeze check allows only this literal to change; this tool does not re-record the
    sha256 pairs derived from them);
  * `evaluation/export_v2/windowed.py`: the `TREE` literal;
  * `scripts/ci/policy_source.py`: `SHAVE_PINS[ref]` (the current pin's entry, copied) and `OPTIN_LIFTED_AT_PIN[ref]`
    (`OPTIN_B3_RANKABLE_LIFT`); the current pin's entries stay;
  * the two docs that quote the pin.

It refuses, and writes nothing, unless `git -C CHECKOUT grep` finds every theorem the new `SHAVE_PINS` entry names declared
at REF. The files are replaced together and put back if any replacement fails. Afterwards it builds the starter pack from
the repository (`evaluation/starter/build_starter_pack.py`), unless `--skip-starter`.

The frozen model pin (`lake-manifest.json`) is never touched. The prose of `policy-trees.json`'s `comment` and the
`ruleSha256` pairs derived from `readout_overlay.py` are not rewritten here.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HEX40 = re.compile(r"[0-9a-f]{40}")

POLICY_TREES = "evaluation/policy-trees.json"
READOUT = "evaluation/export_v2/readout_overlay.py"
PRIMITIVE = "evaluation/export_v2/primitive_overlay.py"
WINDOWED = "evaluation/export_v2/windowed.py"
POLICY_SOURCE = "scripts/ci/policy_source.py"
DOCS = ("docs/CLI.md", "docs/references/windowed-challenge.md")


class RepinError(Exception):
    """The move was refused; nothing was written."""


def _sub_once(text: str, pattern: str, repl: str, what: str) -> str:
    new, n = re.subn(pattern, lambda _m: repl, text, flags=re.M)
    if n != 1:
        raise RepinError(f"{what}: expected exactly one match of {pattern!r}, found {n}")
    return new


def _entry_block(text: str, old: str) -> tuple[int, int]:
    """Character span of the `SHAVE_PINS` entry keyed by `old`: from its key line to the closing `    },` line."""
    start = re.search(rf'^    "{old}": \{{.*\n', text, flags=re.M)
    if not start:
        raise RepinError(f"{POLICY_SOURCE}: SHAVE_PINS has no entry for the current pin {old}")
    end = re.compile(r"^    \},?[ \t]*\n", re.M).search(text, start.end())
    if not end:
        raise RepinError(f"{POLICY_SOURCE}: the SHAVE_PINS entry for {old} has no closing line")
    return start.start(), end.end()


def _shave_theorems(block: str) -> list[str]:
    m = re.search(r'"theorems": \[(.*?)^\s*\]', block, flags=re.M | re.S)
    if not m:
        raise RepinError("the SHAVE_PINS entry has no theorems list")
    return re.findall(r'"([^"\s]+)"', m.group(1))


def policy_source_edit(text: str, old: str, ref: str) -> tuple[str, list[str]]:
    """(`policy_source.py` with the entries for REF added, the theorems REF's SHAVE_PINS entry names)."""
    a, b = _entry_block(text, old)
    block = text[a:b]
    theorems = _shave_theorems(block)
    if f'    "{ref}": {{' not in text:
        key_line, rest = block.split("\n", 1)
        key_line = f'    "{ref}": {{   # ForShor {ref[:7]}: the entry of {old[:7]}, every theorem below re-checked at this commit'
        text = text[:b] + key_line + "\n" + rest + text[b:]
    if f'OPTIN_LIFTED_AT_PIN["{ref}"]' not in text:
        m = re.search(r"^OPTIN_B3_RANKABLE_LIFT = frozenset\(\{[^}]*\}\)\n", text, flags=re.M)
        if not m:
            raise RepinError(f"{POLICY_SOURCE}: no OPTIN_B3_RANKABLE_LIFT definition")
        text = text[:m.end()] + f'OPTIN_LIFTED_AT_PIN["{ref}"] = OPTIN_B3_RANKABLE_LIFT\n' + text[m.end():]
    return text, theorems


def check_theorems(forshor: Path, ref: str, theorems: list[str]) -> None:
    """Every theorem is declared at REF: `git -C CHECKOUT grep` at REF."""
    if not theorems:
        return
    lasts = [name.rsplit(".", 1)[-1] for name in theorems]
    joined = "|".join(re.escape(last) for last in set(lasts))
    pattern = rf"theorem[[:space:]]+([A-Za-z0-9_'.]*\.)?({joined})([^A-Za-z0-9_']|$)"
    try:
        done = subprocess.run(["git", "-C", str(forshor), "grep", "-h", "-E", pattern, ref],
                              capture_output=True, text=True)
    except OSError as exc:
        raise RepinError(f"cannot run git in {forshor}: {exc}") from exc
    if done.returncode == 128 or (done.returncode not in (0, 1)):
        raise RepinError(f"git grep failed in {forshor} at {ref}: {done.stderr.strip()}")
    haystack = done.stdout
    missing = []
    for name, last in zip(theorems, lasts):
        if not re.search(rf"theorem\s+([A-Za-z0-9_'.]*\.)?{re.escape(last)}([^A-Za-z0-9_']|$)", haystack):
            missing.append(name)
    if missing:
        shown = ", ".join(missing[:8]) + (f" and {len(missing) - 8} more" if len(missing) > 8 else "")
        raise RepinError(f"ForShor {ref[:12]} does not declare {len(missing)} theorem(s) the SHAVE_PINS entry names: {shown}")


def _read(repo: Path, rel: str) -> str:
    return (repo / rel).read_text(encoding="utf-8")


def plan(repo: Path, ref: str, tree: str, forshor: Path) -> tuple[dict[str, str], str]:
    """(relative path -> new text, the old pin) for the move, after the theorem check. Writes nothing."""
    for what, value in (("--ref", ref), ("--tree", tree)):
        if not HEX40.fullmatch(value):
            raise RepinError(f"{what} must be a full 40-character lowercase hex sha, got {value!r}")
    trees = json.loads(_read(repo, POLICY_TREES))
    old = trees["forshor"]["ref"]
    source, theorems = policy_source_edit(_read(repo, POLICY_SOURCE), old, ref)
    check_theorems(forshor, ref, theorems)
    trees["forshor"] = {**{k: v for k, v in trees["forshor"].items() if k not in ("ref", "tree")}, "ref": ref, "tree": tree}
    edits = {
        POLICY_TREES: json.dumps(trees, indent=2, ensure_ascii=False) + "\n",
        POLICY_SOURCE: source,
        READOUT: _sub_once(_read(repo, READOUT), r'^VERIFIER_PIN = "[0-9a-f]{40}"$', f'VERIFIER_PIN = "{ref}"', READOUT),
        PRIMITIVE: _sub_once(_read(repo, PRIMITIVE), r'^VERIFIER_PIN = "[0-9a-f]{40}"$', f'VERIFIER_PIN = "{ref}"', PRIMITIVE),
        WINDOWED: _sub_once(_read(repo, WINDOWED), r"^TREE = '[0-9a-f]{40}'$", f"TREE = '{tree}'", WINDOWED),
    }
    for rel in DOCS:
        text = _read(repo, rel)
        if old not in text:
            raise RepinError(f"{rel}: does not quote the current pin {old}")
        edits[rel] = text.replace(old, ref)
    return {rel: text for rel, text in edits.items() if text != _read(repo, rel)}, old


def restore(repo: Path, originals: dict[str, bytes], rels) -> list[str]:
    """Put the saved bytes of each RELS back, by replacement (a hard-linked copy of a file must keep its bytes). Never raises:
    returns a message for each file that could not be restored."""
    failed = []
    for rel in rels:
        tmp = None
        try:
            target = repo / rel
            fd, tmp = tempfile.mkstemp(prefix=target.name + ".", dir=target.parent)
            with os.fdopen(fd, "wb") as handle:
                handle.write(originals[rel])
            os.chmod(tmp, target.stat().st_mode & 0o7777)
            os.replace(tmp, target)
        except BaseException as exc:  # noqa: BLE001 - report and carry on with the remaining files
            failed.append(f"{rel}: {exc!r}")
            if tmp is not None:
                Path(tmp).unlink(missing_ok=True)
    return failed


def write_all(repo: Path, edits: dict[str, str]) -> dict[str, bytes]:
    """Replace every file or none: temp files beside the targets, then `os.replace`, restoring on failure. Returns the original
    bytes of each file, for a caller that has to undo the replacement later."""
    staged: dict[str, Path] = {}
    done: list[str] = []
    originals = {rel: (repo / rel).read_bytes() for rel in edits}
    try:
        for rel, text in edits.items():
            target = repo / rel
            fd, tmp = tempfile.mkstemp(prefix=target.name + ".", dir=target.parent)
            staged[rel] = Path(tmp)  # recorded before anything is written to it
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.chmod(tmp, target.stat().st_mode & 0o7777)
        for rel, tmp in staged.items():
            os.replace(tmp, repo / rel)
            done.append(rel)
    except BaseException as exc:
        for message in restore(repo, originals, done):  # a restore failure is reported, it does not replace the cause
            exc.add_note(f"could not restore {message}")
        raise
    finally:
        for tmp in staged.values():
            tmp.unlink(missing_ok=True)
    return originals


def build_starter(repo: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="starter-") as out:
        done = subprocess.run([sys.executable, str(repo / "evaluation/starter/build_starter_pack.py"), "--no-zip", "--allow-dirty",
                               "--out", out], cwd=repo, capture_output=True, text=True)
    if done.returncode:
        raise RepinError(f"build_starter_pack.py failed after the files were rewritten:\n{done.stdout[-2000:]}{done.stderr[-2000:]}")


def repin(repo: Path, ref: str, tree: str, forshor: Path, *, starter: bool = True) -> list[str]:
    """Move the pin of REPO to REF (tree TREE); returns the files rewritten. If the starter build fails the files are put
    back and RepinError is raised: the move is applied whole or not at all."""
    edits, old = plan(repo, ref, tree, forshor)
    originals = write_all(repo, edits)
    if starter:
        try:
            build_starter(repo)
        except BaseException as exc:
            failed = restore(repo, originals, sorted(edits))
            tail = ("; every file was restored" if not failed else "; COULD NOT RESTORE: " + "; ".join(failed))
            if isinstance(exc, RepinError):
                raise RepinError(f"{exc}{tail}") from exc
            raise RepinError(f"starter build failed ({exc!r}){tail}") from exc
    return sorted(edits)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ref", required=True, help="the ForShor commit to pin (40 hex)")
    ap.add_argument("--tree", required=True, help="the git tree sha of that commit (40 hex)")
    ap.add_argument("--forshor", required=True, type=Path, help="a ForShor git checkout that contains REF")
    ap.add_argument("--repo", type=Path, default=REPO, help=argparse.SUPPRESS)
    ap.add_argument("--skip-starter", action="store_true", help="do not build the starter pack afterwards")
    a = ap.parse_args(argv)
    try:
        files = repin(a.repo, a.ref, a.tree, a.forshor, starter=not a.skip_starter)
    except RepinError as exc:
        print(f"repin_forshor: refused: {exc}", file=sys.stderr)
        return 1
    print(f"pinned ForShor {a.ref} (tree {a.tree}); rewrote:")
    for rel in files:
        print(f"  {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
