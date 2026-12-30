"""Freed-shape corpus (rule-freeing workstream WS-V, stage S2a "P0-corpus"). No Lean runs here and nothing touches the network.

WHY. The gate-surface corpus (`source_gate_surface`, 1941 sources) holds no body for most of the shapes a row of the rule-freeing
plan will free, so an emulated gate edit flips 0 pairs for them. This module adds, as DATA, the missing shapes: for every
in-scope row, minimal deterministic inputs that exercise exactly the combination the row frees (`role=free`), the control shapes
that must stay refused (`role=keep`) and the neighbours that are accepted today and must stay so (`role=neighbour`). Every shape
is run against the BASE tree and its outcome is frozen, so a row's flip is an exact triple (shape, base outcome, expected-after).

TWO KINDS OF SHAPE.
  * `TextShape`: a Lean source body. It is crossed with the gate's 2 boards x 10 headers exactly like the main corpus
    (`extra|<ROW>/<case>|<Board>|<header>`) and run through the 12 entry points of `source_gate_surface.observe`. Its baseline is
    `freeing_data/freed_corpus_surface.json.gz`, in the SAME format as `pre_free_surface.json.gz`, so `freeing_pre_free.diff` sees
    it. A free text shape carries a TWIN: a body the gate admits today that differs only in the freed element and has the same
    line layout. The expected-after verdict of every pair the freed refusal blocks is the twin's verdict on the same
    (board, header, entry point): accepted -> a flip, refused otherwise (the next refusal) -> a text change.
  * `CallShape`: a call into a pure-Python refusal layer below the gate (overlay `check_design`, intake binders, archive,
    request filter, ...) with a deterministic input built in code. The outcome (accepted, or refused with type, rule id and
    message) is frozen. Engine-dependent shapes are skipped where the engine is not importable (hosted CI installs pytest only).

THE FLIP PLAN. `freeing_data/freed_flip_plan.json` is the flip list in `freeing_pre_free` format (rows[].flips/textChanges with
`expect`), generated from the shapes (the S1 draft entries of rows A1 and E1 are kept verbatim: they were measured by a scratch
emulation of the gate edit). `plan_check` replays the plan against the baseline with the predicted after-state and requires
`validate_flips == []` and an empty `diff`.

    python scripts/ci/freeing_corpus.py record     # (re)write the data (base commit only)
    python scripts/ci/freeing_corpus.py check      # re-run every shape against the tree, compare with the data
    python scripts/ci/freeing_corpus.py show ID    # one shape's outcome

LEAN-BLIND. A shape is `lean-blind` (`blindLayers` non-empty) when a layer below the evaluated one needs Lean to decide it; the
reason is recorded per layer. Nothing here claims a freed shape is accepted by Lean or priced: only that the pure-Python layer
refuses it today, with this id and message.
"""
from __future__ import annotations

import argparse
import copy
import gzip
import hashlib
import importlib
import json
import re
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = HERE / "freeing_data"
SHAPES = DATA / "freed_shapes.json"
SURFACE = DATA / "freed_corpus_surface.json.gz"
PLAN = DATA / "freed_flip_plan.json"
DRAFT = DATA / "freed_flip_draft_s1.json"          # the S1 draft: its measured A1/E1 rows are carried into the plan verbatim
SCHEMA = "freeing.freed-shapes/v1"
sys.path[:0] = [str(ROOT), str(HERE), str(ROOT / "evaluation"), str(ROOT / "scripts"), str(ROOT / "evaluation" / "starter"),
                str(ROOT / "evaluation" / "export_v2" / "pytests")]

import freeing_pre_free as fpf  # noqa: E402
import source_gate_surface as sgs  # noqa: E402

#: Every row of the in-scope list (DOSSIER mission). H3 is deferred; B2 covers RULE-125; B3-A is route A only.
IN_SCOPE_ROWS = ("A1", "A2", "B1", "B2", "B3-A", "C1", "C2", "C3", "C4", "C5", "D1", "D2", "D3", "D4", "D5", "E1", "E3", "F2", "F3",
                 "F4", "G1", "G2", "G3", "H2", "H4", "H5", "H6", "H7", "I1", "I3", "I6")
#: Row modules, one per row group: each defines `TEXT_SHAPES` and `CALL_SHAPES` (either may be empty).
ROW_MODULES = ("freeing_corpus_rows_a", "freeing_corpus_rows_b", "freeing_corpus_rows_c", "freeing_corpus_rows_d")
ROLES = ("free", "keep", "neighbour")
BOARDS = tuple(sgs.BOARDS)
HEADERS = dict(sgs.HEADERS)
ID_RE = re.compile(r"R:[A-Za-z0-9_\-]+")


def h(text) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------------- shape types
@dataclass
class TextShape:
    """A Lean source body crossed with boards x headers. `body` goes between `namespace <Board>` and `end <Board>`.

    `freed`: regex that the BASE refusal message of every pair the row frees matches (role free) or that the refusals which must
    stay match (role keep). `twin`: body the gate admits today, same line layout (role free only). `sources`: optional explicit
    `{(board_key, header_key): full source}` for shapes that do not factor over the standard axes (a tree board)."""
    id: str
    row: str
    role: str
    body: str = ""
    freed: str = ""
    twin: str = ""
    boards: tuple = BOARDS
    headers: tuple = tuple(HEADERS)
    sources: Optional[dict] = None
    after: str = ""
    blind_layers: dict = field(default_factory=dict)
    note: str = ""
    twin_sources: Optional[dict] = None
    #: role keep only: the rows whose edit MOVES this shape's refusal message (it stays refused, with another text). Every pair refused
    #: with `freed` is then a declared text change of the first row listed. A keep that overlaps a free regex without this is an error.
    moves_with: tuple = ()
    #: role keep only: the keep shares its refusal MESSAGE with a free shape (one refusal site, two preconditions) but must stay exactly as
    #: it is: the freeing edit has to dispatch on the freed precondition only. The value says which precondition differs.
    unchanged_because: str = ""
    #: role free only: why the exact counts hold only if more than the row's own edit lands (kept out of the plan's exact patterns)
    conditional: str = ""
    #: the (board, header) pair shown in the readable summary of the data file
    primary: tuple = ("PolicySubmission", "policy+fullrun")


@dataclass
class CallShape:
    """A call into a pure-Python layer. `run` takes no argument, builds its deterministic input and calls the layer; a refusal is
    any exception it raises. `subject` names the refusing function (`module.function`). `freed`: regex for the base refusal
    message (free/keep) or None (neighbour, accepted today)."""
    id: str
    row: str
    role: str
    run: Callable[[], Any]
    subject: str
    layer: str                       # overlay | intake | request | archive | pricing | constants
    freed: Optional[str] = None
    after: str = ""
    blind_layers: dict = field(default_factory=dict)
    note: str = ""
    needs_engine: bool = True
    digest_result: bool = False      # freeze a hash of the accepted result too


def apply_annotations(texts, calls) -> list:
    """Apply the review dispositions of `freeing_corpus_annotations` (see there) to the shapes; returns the surviving text shapes."""
    import freeing_corpus_annotations as an
    out = []
    for s in texts:
        if s.id in an.DROP:
            continue
        if s.id in an.RENAME:
            s.id, s.row = an.RENAME[s.id]
        if s.freed in an.FREED_REWRITES:
            s.freed = an.FREED_REWRITES[s.freed]
        if s.id in an.MOVES_WITH:
            s.moves_with = an.MOVES_WITH[s.id]
        if s.id in an.UNCHANGED_BECAUSE:
            s.unchanged_because = an.UNCHANGED_BECAUSE[s.id]
        if s.id in an.CONDITIONAL:
            s.conditional = an.CONDITIONAL[s.id]
        if s.role == "neighbour" and not s.blind_layers:      # accepted by the gate only: Lean's own check was not run (review finding F9)
            s.blind_layers = {"lean:PolicyCheck": "decided by ForShor's Lean check after this layer; not evaluated here"}
        out.append(s)
    for s in calls:
        if s.id in an.ROLE_KEEP:
            s.role = "keep"
            s.after = ""
            s.note = (s.note + " " if s.note else "") + "RULE-033's 256-band ceiling stays (lane I): only the k limit is raised"
    return out


def load_registry():
    """(text shapes, call shapes) of every row module, with the structural rules enforced."""
    texts, calls = [], []
    for name in ROW_MODULES:
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as error:
            if error.name == name:
                continue
            raise
        texts += list(getattr(mod, "TEXT_SHAPES", ()))
        calls += list(getattr(mod, "CALL_SHAPES", ()))
    texts = apply_annotations(texts, calls)
    for s in texts:
        narrow_boards(s)
    FREE_BY_ROW.clear()
    for s in texts:
        if s.role == "free" and not s.conditional:
            FREE_BY_ROW.setdefault(s.row, set()).add(s.freed)
    for row in FREE_BY_ROW:
        FREE_BY_ROW[row] = sorted(FREE_BY_ROW[row])
    problems = validate_registry(texts, calls)
    if problems:
        raise ValueError("freed-shape registry is malformed:\n  " + "\n  ".join(problems))
    return texts, calls


#: Selectors whose PTP-board refusal belongs to rows F2 (leaf) and D4 (sliced adder): any other shape crossing the PTP board with one
#: would see its PTP pairs change when F2 or D4 lands, an effect no other row declares. Such shapes run on the PP board only.
PTP_OWNED = re.compile(r"slicedAdd|submittedPhaseLeaf")
PTP_OWNERS = ("D4", "F2")


def narrow_boards(shape: TextShape) -> None:
    if not shape.sources and "PTPPolicySubmission" in shape.boards and shape.row not in PTP_OWNERS and PTP_OWNED.search(shape.body):
        shape.boards = tuple(b for b in shape.boards if b != "PTPPolicySubmission")


def validate_registry(texts, calls) -> list:
    problems, seen = [], set()
    for s in list(texts) + list(calls):
        if s.id in seen:
            problems.append(f"{s.id}: duplicate id")
        seen.add(s.id)
        if not re.fullmatch(r"[A-Z][A-Z0-9]*(?:-[A-Za-z0-9]+)?/[a-z0-9][a-z0-9+.\-]*", s.id) or s.id.split("/")[0] != s.row:
            problems.append(f"{s.id}: id must be `<row>/<kebab-case>` and start with its own row ({s.row})")
        if s.row not in IN_SCOPE_ROWS and not s.row.startswith("K-"):
            problems.append(f"{s.id}: row {s.row} is not in scope")
        if s.role not in ROLES:
            problems.append(f"{s.id}: role must be one of {ROLES}")
    for i in JOINT:
        if i not in seen:
            problems.append(f"JOINT names an unknown shape {i}")
    for s in texts:
        if s.moves_with and s.role != "keep":
            problems.append(f"{s.id}: moves_with is for keep shapes")
        if s.conditional and s.role != "free":
            problems.append(f"{s.id}: conditional is for free shapes")
        if not (s.body or s.sources):
            problems.append(f"{s.id}: a text shape needs a body or explicit sources")
        if s.role in ("free", "keep") and not s.freed:
            problems.append(f"{s.id}: `freed` (the base message regex) is required for roles free and keep")
        if s.role == "free" and not (s.twin or s.twin_sources):
            problems.append(f"{s.id}: a free text shape needs a twin (the admitted look-alike)")
        for rx in (s.freed,):
            try:
                re.compile(rx or "")
            except re.error as error:
                problems.append(f"{s.id}: bad regex {rx!r}: {error}")
    for s in calls:
        if s.role in ("free", "keep") and not s.freed:
            problems.append(f"{s.id}: `freed` is required for roles free and keep")
        if s.role == "neighbour" and s.freed:
            problems.append(f"{s.id}: a neighbour is accepted today; it has no `freed`")
    return problems


# ---------------------------------------------------------------------------------------------------- text shapes
def _compose(board, header_key, body):
    return f"{HEADERS[header_key]}namespace {board}\n{body}\nend {board}\n"


def text_sources(shape: TextShape, twin: bool = False) -> dict:
    """`{name: source}` of a shape (or of its twin): `extra|<id>|<Board>|<header>`; the twin uses the same names."""
    out = {}
    explicit = shape.twin_sources if twin else shape.sources
    if explicit:
        for (board, header), src in explicit.items():
            out[f"extra|{shape.id}|{board}|{header}"] = src
        if not twin or shape.twin_sources:
            return out
    body = shape.twin if twin else shape.body
    for board in shape.boards:
        for header in shape.headers:
            out[f"extra|{shape.id}|{board}|{header}"] = _compose(board, header, body)
    return out


def message_id(text):
    m = ID_RE.search(text or "")
    return m[0] if m else None


def entry_summary(row) -> dict:
    ok = row[0] == "ok"
    return {"ok": ok, "type": None if ok else row[0], "id": None if ok else message_id(row[1]),
            "msg": None if ok else row[1][:240], "msgSha256": h(row[1])}


def observe_all(shapes) -> dict:
    """`{name: {entry point: (verdict, text)}}` over every text shape (main sources only, not twins)."""
    out = {}
    for s in shapes:
        for name, src in text_sources(s).items():
            out[name] = sgs.observe(src)
    return out


_TWIN_CACHE: dict = {}


def twin_observe(shape: TextShape) -> dict:
    key = shape.id if shape.body or shape.twin_sources else None
    if key and key in _TWIN_CACHE and _TWIN_CACHE[key][0] == (shape.twin, shape.twin_sources):
        return _TWIN_CACHE[key][1]
    out = {}
    for name, src in text_sources(shape, twin=True).items():
        out[name] = sgs.observe(src)
    if key:
        _TWIN_CACHE[key] = ((shape.twin, shape.twin_sources), out)
    return out


def predicted(shape: TextShape, observed: dict, twin: dict) -> dict:
    """The expected-after surface of a FREE text shape's pairs: for every pair refused at base with a message matching `freed`,
    the twin's verdict at the same (source, entry point); everything else is unchanged. Returns
    `{"flips": [(name, ep)], "textChanges": [(name, ep)], "after": {name: {ep: [ok, h12]}}}`."""
    rx = re.compile(shape.freed)
    flips, texts, after = [], [], {}
    for name, rows in observed.items():
        after[name] = {}
        for ep, row in rows.items():
            now = row
            if row[0] != "ok" and rx.search(row[1]):
                now = twin[name][ep]
                if now[0] == "ok":
                    flips.append((name, ep))
                elif now[1] != row[1]:
                    texts.append((name, ep))
                else:
                    now = row                      # the twin refuses with the same text: nothing moved
            after[name][ep] = [now[0] == "ok", fpf.h(now[1])[:12]]
    return {"flips": flips, "textChanges": texts, "after": after}


def moved_pairs(shape: TextShape, observed: dict, free_by_row=None) -> list:
    """A keep that moves: every pair refused at base with a message matching its own `freed`, or the `freed` of a free shape of a row in
    `moves_with`, changes text (it stays refused)."""
    rxs = [re.compile(shape.freed)] + [re.compile(f) for row in shape.moves_with for f in (free_by_row or FREE_BY_ROW).get(row, ())]
    return [(n, ep) for n, rows in observed.items() for ep, r in rows.items() if r[0] != "ok" and any(rx.search(r[1]) for rx in rxs)]


FREE_BY_ROW: dict = {}          # row -> sorted free regexes, filled by load_registry


def counts_by_ep(pairs) -> dict:
    out = {}
    for _name, ep in pairs:
        out[ep] = out.get(ep, 0) + 1
    return dict(sorted(out.items()))


def text_record(shape: TextShape, observed_rows: dict, twin_rows: Optional[dict]) -> dict:
    primary = f"extra|{shape.id}|{shape.primary[0]}|{shape.primary[1]}"
    rows = observed_rows.get(primary) or next(iter(observed_rows.values()))
    rec = {"kind": "text", "id": shape.id, "row": shape.row, "role": shape.role, "freed": shape.freed, "after": shape.after,
           "blindLayers": shape.blind_layers, "leanBlind": bool(shape.blind_layers), "note": shape.note,
           "body": shape.body, "twin": shape.twin,
           "boards": sorted({b for b, _ in shape.sources}) if shape.sources else list(shape.boards), "headers": list(shape.headers),
           "movesWith": list(shape.moves_with), "unchangedBecause": shape.unchanged_because, "conditional": shape.conditional,
           "sources": len(observed_rows), "primary": {"source": primary, "entries": {ep: entry_summary(r) for ep, r in rows.items()
                                                                                    if ep not in ("default_selectors", "without_default_selectors", "selector_cause")}}}
    if shape.sources:
        rec["explicitSources"] = {f"{b}|{hd}": src for (b, hd), src in sorted(shape.sources.items())}
    if shape.twin_sources:
        rec["explicitTwinSources"] = {f"{b}|{hd}": src for (b, hd), src in sorted(shape.twin_sources.items())}
    if shape.moves_with:
        rec["expected"] = {"flips": 0, "textChanges": len(moved_pairs(shape, observed_rows)),
                           "textChangesByEntry": counts_by_ep(moved_pairs(shape, observed_rows)), "stillRefused": True}
    if twin_rows is not None:
        pred = predicted(shape, observed_rows, twin_rows)
        rec["expectedIfLifted" if shape.conditional else "expected"] = {"flips": len(pred["flips"]), "flipsByEntry": counts_by_ep(pred["flips"]),
                           "textChanges": len(pred["textChanges"]), "textChangesByEntry": counts_by_ep(pred["textChanges"])}
    return rec


# ---------------------------------------------------------------------------------------------------- call shapes
def engine_ready() -> bool:
    try:
        from export_v2 import engine
        engine.load()
        return True
    except Exception:
        return False


def run_call(shape: CallShape) -> dict:
    try:
        result = shape.run()
    except ImportError:                              # an environment gap is never a recorded refusal
        raise
    except Exception as error:                       # the layers' refusals are the observable
        cls = getattr(error, "cls", None) or message_id(str(error))
        return {"outcome": "refused", "type": type(error).__name__, "id": cls, "msg": str(error)[:240], "msgSha256": h(str(error))}
    out = {"outcome": "accepted"}
    if shape.digest_result:
        out["resultSha256"] = h(json.dumps(result, sort_keys=True, default=str))
    return out


def call_record(shape: CallShape, base: dict) -> dict:
    return {"kind": "call", "id": shape.id, "row": shape.row, "role": shape.role, "layer": shape.layer, "subject": shape.subject,
            "freed": shape.freed, "after": shape.after, "blindLayers": shape.blind_layers, "leanBlind": bool(shape.blind_layers),
            "note": shape.note, "needsEngine": shape.needs_engine, "base": base}


def call_problems(shape: CallShape, base: dict) -> list:
    """The role contract of a call shape against its base outcome."""
    out = []
    if shape.role in ("free", "keep"):
        if base["outcome"] != "refused":
            out.append(f"{shape.id}: role {shape.role} but it is ACCEPTED at base")
        elif not re.search(shape.freed, base["msg"]):
            out.append(f"{shape.id}: base message does not match freed {shape.freed!r}: {base['msg'][:120]}")
    elif base["outcome"] != "accepted":
        out.append(f"{shape.id}: a neighbour must be accepted at base, it is refused: {base.get('msg', '')[:120]}")
    return out


def text_problems(shape: TextShape, observed_rows: dict, twin_rows: Optional[dict], free_regexes=()) -> list:
    """`free_regexes`: [(shape id, regex)] of every free shape of the registry (for the keep-overlap rule)."""
    out = []
    rx = re.compile(shape.freed) if shape.freed else None
    refused = [(n, ep, r) for n, rows in observed_rows.items() for ep, r in rows.items() if r[0] != "ok"]
    hit = [x for x in refused if rx and rx.search(x[2][1])]
    if shape.role in ("free", "keep") and not hit:
        out.append(f"{shape.id}: no pair is refused with a message matching freed={shape.freed!r} (a shape the gate admits today frees nothing)")
    if shape.role == "free":
        pred = predicted(shape, observed_rows, twin_rows)
        if not pred["flips"]:
            out.append(f"{shape.id}: the twin accepts nothing, so the shape flips no pair: fix the twin or the headers")
        bad = [(n, ep) for n, ep in pred["flips"] if not any(n == a and ep == b for a, b, _ in hit)]
        if bad:
            out.append(f"{shape.id}: internal: a predicted flip is not a freed refusal {bad[:2]}")
        twin_refused = [(n, ep) for n, rows in twin_rows.items() for ep, r in rows.items() if r[0] != "ok" and ep == "validate"
                        and n.endswith(f"|{shape.primary[0]}|{shape.primary[1]}")]
        if twin_refused:
            out.append(f"{shape.id}: the twin is refused at the primary pair: {twin_refused[0]} (a twin must be an admitted body)")
    if shape.role == "neighbour":
        if any(ep == "validate" and r[0] != "ok" for _n, ep, r in refused if _n.endswith(f"|{shape.primary[0]}|{shape.primary[1]}")):
            out.append(f"{shape.id}: a neighbour must be accepted by `validate` at its primary pair")
    if shape.role == "keep" and free_regexes:
        overlap = sorted({fid for fid, frx in free_regexes if fid != shape.id and any(
            re.search(frx, r[1]) for _n, ep, r in refused)})
        if overlap and not shape.moves_with and not shape.unchanged_because:
            out.append(f"{shape.id}: refused with the message of free shape(s) {overlap[:3]}: declare moves_with (the row whose edit moves "
                       "it), unchanged_because (same site, other precondition) or rebody the control so its refusal is its own")
        if shape.moves_with and shape.unchanged_because:
            out.append(f"{shape.id}: moves_with and unchanged_because are exclusive")
        if (shape.moves_with or shape.unchanged_because) and not overlap:
            out.append(f"{shape.id}: moves_with {shape.moves_with} but no free shape's message matches it: drop moves_with")
    if shape.role == "keep":
        primary = f"extra|{shape.id}|{shape.primary[0]}|{shape.primary[1]}"
        if primary in observed_rows and all(observed_rows[primary][e][0] == "ok" for e in ("validate", "check_full_run_selector")):
            out.append(f"{shape.id}: a keep shape is accepted by validate and check_full_run_selector at its primary pair")
    return out


# ---------------------------------------------------------------------------------------------------- the data
def build(include_calls: bool = True) -> dict:
    texts, calls = load_registry()
    observed_all, records, problems = {}, [], []
    surface = {}
    free_rx = [(s.id, s.freed) for s in texts if s.role == "free"]
    for s in texts:
        rows = {n: sgs.observe(src) for n, src in text_sources(s).items()}
        twin = twin_observe(s) if s.role == "free" else None
        problems += text_problems(s, rows, twin, free_rx)
        records.append(text_record(s, rows, twin))
        surface.update(fpf.surface(rows))
        observed_all.update(rows)
    ready = include_calls and engine_ready()
    skipped = []
    for s in calls:
        if s.needs_engine and not ready:
            skipped.append(s.id)
            continue
        base = run_call(s)
        problems += call_problems(s, base)
        records.append(call_record(s, base))
    return {"records": records, "surface": surface, "problems": problems, "skippedCalls": skipped, "texts": texts, "calls": calls}


def corpus_surface_snapshot(surface: dict) -> dict:
    return {"schema": "freeing.freed-corpus-surface/v1", "baseCommit": fpf.BASE_COMMIT, "entryPoints": list(sgs.ENTRY_POINTS),
            "sources": len(surface), "surface": surface}


def write_json(path: Path, obj):
    path.write_text(json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def write_gz(path: Path, obj):
    path.write_bytes(gzip.compress(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode(), mtime=0))


def load_surface() -> dict:
    return json.loads(gzip.decompress(SURFACE.read_bytes()))


def load_shapes() -> dict:
    return json.loads(SHAPES.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------------------------------- the flip plan
#: Free shapes that flip only when ANOTHER row is freed too (the next refusal on the text is that row's). The twin prediction states the
#: final, both-rows verdict; the plan names the pair so a row dropped from a train drops these shapes' flips with it.
JOINT = {**__import__("freeing_corpus_annotations").JOINT_EXTRA, "E1/hybrid-cuts-step5-catalytic-global-synthesis": ("A1",), "E1/hybrid-step1-catalytic-global-synthesis": ("A1",),
         "E1/hybrid-step2-catalytic-comparator-rotations": ("A1",), "C2/intake-catalytic-step5-beside-hybrid-driver": ("A1",),
         "H5/step4-fallback-hybrid-rotations-leaf": ("A2",), "H5/step4-mixed-hybrid-cma-leaf": ("A2",),
         "H5/leaf-cma-step4-method-hybrid": ("A2",), "H5/leaf-rotations-step4-method-hybrid": ("A2",)}
DRAFT_ROW = {"B3-A": "B3A"}          # the S1 draft's name for the row


def plan_rows(texts, observed_by_shape, calls=()) -> list:
    """Flip-plan rows (freeing_pre_free format) for EVERY in-scope row, in row order. A row's gate flips come from its free text
    shapes (twin prediction); rows A1/E1 keep the S1 draft's measured entries verbatim and add the extra shapes' patterns. A row
    with no gate refusal has `flips: []` and names its free call shapes (`callShapes`) and the layer they refuse at: its guard
    is the frozen call outcomes (`freed_shapes.json`), the price replay and entry_kind, not the gate surface."""
    by_row = {}
    for s in texts:
        if s.role == "keep" and s.moves_with:           # a control whose message moves: a declared text change of the moving row
            ent = by_row.setdefault(s.moves_with[0], {"flips": [], "textChanges": [], "shapes": [], "moved": [], "conditional": {}})
            ent["moved"].append(s.id)
            ent["textChanges"].append({"source": f"extra|{s.id}|*", "entry": "*", "expect": len(moved_pairs(s, observed_by_shape[s.id]))})
            continue
        if s.role != "free":
            continue
        pred = predicted(s, observed_by_shape[s.id], twin_observe(s))
        ent = by_row.setdefault(s.row, {"flips": [], "textChanges": [], "shapes": [], "moved": [], "conditional": {}})
        if s.conditional:
            ent["conditional"][s.id] = {"why": s.conditional, "flipsIfLifted": len(pred["flips"]), "textChangesIfLifted": len(pred["textChanges"])}
            continue
        ent["shapes"].append(s.id)
        if pred["flips"]:
            ent["flips"].append({"source": f"extra|{s.id}|*", "entry": "*", "expect": len(pred["flips"])})
        if pred["textChanges"]:
            ent["textChanges"].append({"source": f"extra|{s.id}|*", "entry": "*", "expect": len(pred["textChanges"])})
    call_ids = {}
    for s in calls:
        if s.role == "free":
            call_ids.setdefault(s.row, []).append(s.id)
    draft = {r["row"]: r for r in json.loads(DRAFT.read_text())["rows"]} if DRAFT.exists() else {}
    out = []
    for row in IN_SCOPE_ROWS:
        d = draft.get(DRAFT_ROW.get(row, row))
        ent = by_row.get(row, {"flips": [], "textChanges": [], "shapes": [], "moved": [], "conditional": {}})
        merged = {"row": row, "rule": (d or {}).get("rule"), "dependsOn": (d or {}).get("dependsOn", []),
                  "flips": [], "textChanges": [], "newSources": [], "newIds": [], "removedIds": [], "siteChanges": [],
                  "corpusShapes": ent["shapes"], "callShapes": sorted(call_ids.get(row, []))}
        if ent["moved"]:
            merged["keepShapesThatMove"] = ent["moved"]
        if ent["conditional"]:
            merged["conditionalShapes"] = ent["conditional"]
        import freeing_corpus_annotations as an
        if row in an.ROW_REQUIRES:
            merged["requires"] = an.ROW_REQUIRES[row]
        if row in ("A1", "E1") and d is not None:
            merged["flips"] = copy.deepcopy(d["flips"])
            merged["textChanges"] = copy.deepcopy(d["textChanges"])
            merged["measuredBy"] = "S1 scratch emulation of the gate edit (main-corpus bodies); the extra shapes by twin prediction"
        merged["flips"] += ent["flips"]
        merged["textChanges"] += ent["textChanges"]
        if not merged["flips"]:
            merged["flipsNote"] = ("no refusal on the gate surface: the row is guarded by the frozen call outcomes of its free call "
                                   "shapes (freed_shapes.json), entry_kind stability and the price replay")
        joint = {i: list(JOINT[i]) for i in merged["corpusShapes"] + merged["callShapes"] if i in JOINT}
        if joint:
            merged["jointShapes"] = joint
        if d is not None and d.get("siteChangesPlanned"):
            merged["siteChangesPlanned"] = d["siteChangesPlanned"]
        out.append(merged)
    return out


def build_plan(texts, observed_by_shape, calls=()) -> dict:
    return {"schema": "freeing.pre-free-flips/v1", "status": "PLAN (P0-corpus): the flips each row will make, exact per recorded shape; "
            "the live list (pre_free_flips.json) stays rows: [] until a row's branch lands", "baseCommit": fpf.BASE_COMMIT,
            "rows": plan_rows(texts, observed_by_shape, calls)}


#: Main-corpus bodies of the S1 draft (rows A1, E1): (row, free body, admitted twin body, freed-message regex). The twin method must
#: reproduce the draft's measured counts, which is its validation.
MAIN_CHECKS = (
    ("A1", "fullrun/cma-hybrid-catalytic-step", "fullrun/synthesis-hybrid-step", r"catalytic phase-product step"),
    ("E1", "fullrun/cma-catalytic-step-and-rotation", "fullrun/synthesis-step-and-family", r"together with a synthesis method"),
)


def main_predicted(body, twin_body, freed) -> dict:
    """`predicted` for a main-corpus body: the twin of `Board|header|<body>` is `Board|header|<twin_body>`."""
    src = dict(sgs.sources())
    observed = {n: sgs.observe(s) for n, s in src.items() if n.endswith(f"|{body}")}
    twin = {n: sgs.observe(src[n[: -len(body)] + twin_body]) for n in observed}
    return predicted(TextShape(id="X/x", row="X", role="free", body="x", freed=freed, twin="x"), observed, twin)


def plan_check(plan: dict, texts, observed_by_shape) -> dict:
    """Replay `plan` against the baseline with the predicted after-state of every free text shape (and of the S1 draft's main-corpus
    bodies, by the same twin method) and return the `freeing_pre_free.diff` report."""
    base_main = fpf.load_surface()
    base = dict(base_main["surface"])
    base.update(load_surface()["surface"])
    now = copy.deepcopy(base)
    for s in texts:
        if s.role == "keep" and s.moves_with:
            for name, ep in moved_pairs(s, observed_by_shape[s.id]):
                now[name][ep] = [False, "moved-" + fpf.h(s.id)[:6]]
            continue
        if s.role != "free" or s.conditional:
            continue
        for name, rows in predicted(s, observed_by_shape[s.id], twin_observe(s))["after"].items():
            now[name] = rows
    for _row, body, twin_body, freed in MAIN_CHECKS:
        for name, rows in main_predicted(body, twin_body, freed)["after"].items():
            now[name] = rows
    return {"report": fpf.diff(base, now, plan, base_main["refusalSites"], base_main["refusalSites"]), "base": base, "now": now}


# ---------------------------------------------------------------------------------------------------- command line
def cmd_record() -> int:
    import freeing_freeze
    freeing_freeze.require_base(fpf.RECORD_GUARD)
    b = build()
    if b["skippedCalls"]:
        print("refusing to record: the engine is not importable, these call shapes cannot be evaluated:", b["skippedCalls"])
        return 2
    if b["problems"]:
        print("\n".join(b["problems"]))
        return 1
    texts = b["texts"]
    observed_by_shape = {s.id: {n: sgs.observe(src) for n, src in text_sources(s).items()} for s in texts}
    doc = {"schema": SCHEMA, "baseCommit": fpf.BASE_COMMIT, "inScopeRows": list(IN_SCOPE_ROWS),
           "shapes": sorted(b["records"], key=lambda r: r["id"])}
    DATA.mkdir(exist_ok=True)
    write_json(SHAPES, doc)
    write_gz(SURFACE, corpus_surface_snapshot(b["surface"]))
    plan = build_plan(texts, observed_by_shape, b["calls"])
    write_json(PLAN, plan)
    chk = plan_check(plan, texts, observed_by_shape)
    bad = {k: v for k, v in chk["report"].items() if v}
    print(f"recorded {len(doc['shapes'])} shapes ({len(texts)} text, {len(b['calls'])} call), {len(b['surface'])} extra gate sources; "
          f"plan rows {len(plan['rows'])}; plan_check {'clean' if not bad else bad}")
    return 0 if not bad else 1


def cmd_plan() -> int:
    """Regenerate ONLY the flip plan (gate surface; no engine, seconds) and replay it."""
    texts, calls = load_registry()
    observed_by_shape = {s.id: {n: sgs.observe(src) for n, src in text_sources(s).items()} for s in texts}
    plan = build_plan(texts, observed_by_shape, calls)
    write_json(PLAN, plan)
    bad = {k: v for k, v in plan_check(plan, texts, observed_by_shape)["report"].items() if v}
    print(f"plan rows {len(plan['rows'])}; plan_check {'clean' if not bad else bad}")
    return 0 if not bad else 1


def cmd_check() -> int:
    b = build()
    rc = 0
    if b["problems"]:
        print("\n".join(b["problems"]))
        rc = 1
    data = {r["id"]: r for r in load_shapes()["shapes"]}
    now = {r["id"]: r for r in b["records"]}
    for i in sorted(set(data) | set(now)):
        if i in b["skippedCalls"]:
            continue
        if data.get(i) != now.get(i):
            print("MOVED", i)
            rc = 1
    base = load_surface()["surface"]
    for name in sorted(set(base) | set(b["surface"])):
        if base.get(name) != b["surface"].get(name):
            print("SURFACE MOVED", name)
            rc = 1
    print("freed corpus:", "unchanged" if rc == 0 else "MOVED", f"({len(now)} shapes, {len(b['skippedCalls'])} skipped without the engine)")
    return rc


def cmd_lint() -> int:
    """Evaluate the registry against the tree WITHOUT touching the data: structural rules, role contracts, per-row counts."""
    b = build()
    print("\n".join(b["problems"]) or "no problems")
    rows = {}
    for r in b["records"]:
        rows.setdefault(r["row"], {"free": 0, "keep": 0, "neighbour": 0, "blind": 0})
        rows[r["row"]][r["role"]] += 1
        rows[r["row"]]["blind"] += bool(r["leanBlind"])
    for row in sorted(rows):
        print(f"{row:8s}", rows[row])
    print("rows without a shape:", [r for r in IN_SCOPE_ROWS if r not in rows])
    if b["skippedCalls"]:
        print("skipped without the engine:", b["skippedCalls"])
    return 1 if b["problems"] else 0


def cmd_show(shape_id: str) -> int:
    texts, calls = load_registry()
    for s in texts:
        if s.id == shape_id:
            rows = {n: sgs.observe(src) for n, src in text_sources(s).items()}
            print(json.dumps(text_record(s, rows, twin_observe(s) if s.role == "free" else None), indent=1, ensure_ascii=False))
            return 0
    for s in calls:
        if s.id == shape_id:
            print(json.dumps(call_record(s, run_call(s)), indent=1, ensure_ascii=False))
            return 0
    print("no such shape", shape_id)
    return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["record", "check", "show", "lint", "plan"])
    ap.add_argument("id", nargs="?")
    a = ap.parse_args(argv)
    return {"record": cmd_record, "check": cmd_check, "lint": cmd_lint, "plan": cmd_plan}.get(a.mode, lambda: cmd_show(a.id))()


if __name__ == "__main__":
    sys.exit(main())
