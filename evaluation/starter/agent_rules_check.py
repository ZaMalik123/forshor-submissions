"""Completeness checks for `pack/AGENT_RULES.md`: every `R:` id that the code can emit is in the document, the document names no other id,
and the limits that the document states are the numbers in the code. The code is the source: a change of an id or a limit in the code fails
a test until the document follows.

Used by `test_pack_docs.py` (on the built pack) and by `scripts/ci/test_docs.py` (on the repository file)."""
import ast
import json
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOC = "evaluation/starter/pack/AGENT_RULES.md"

#: A refusal id. A trailing `*`, `{` or `-` means a pattern or a family name in prose, not an id.
ID = re.compile(r"R:([a-z][a-z0-9-]*[a-z0-9])(?![a-z0-9*{-])")
#: The code that can emit a refusal id: the source gate, the intake, and every module of the export (not its tests).
CODE_FILES = ("scripts/ci/policy_source.py", "evaluation/intake_v2.py")
CODE_DIR = "evaluation/export_v2/"


def code_paths(root=REPO):
    tracked = subprocess.run(["git", "ls-files", *CODE_FILES, CODE_DIR], cwd=root, capture_output=True, text=True, check=True).stdout.split()
    return [p for p in tracked if p.endswith(".py") and "/pytests/" not in p and not Path(p).name.startswith("test_")]


def emitted_ids(root=REPO):
    ids = set()
    for path in code_paths(root):
        ids.update(ID.findall((Path(root) / path).read_text(encoding="utf-8")))
    return ids


def doc_ids(text):
    return set(ID.findall(text))


def _read(root, path):
    return (Path(root) / path).read_text(encoding="utf-8")


def _number(root, path, name):
    """The value of the module constant `name = ...` in `path`, read as text (nothing is imported or run)."""
    match = re.search(rf"^{name}\s*=\s*(.+?)\s*(?:#.*)?$", _read(root, path), re.M)
    if match is None:
        raise KeyError(f"{path} has no constant {name}")
    return _evaluate(match.group(1).replace("_", ""))


def _evaluate(expression):
    def walk(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            return walk(node.left) * walk(node.right)
        raise ValueError(f"not a plain number: {expression}")
    return walk(ast.parse(expression, mode="eval").body)


def _first(root, path, pattern):
    match = re.search(pattern, _read(root, path), re.S)
    if match is None:
        raise KeyError(f"{path} has no text that matches {pattern!r}")
    return match.group(1)


def limits(root=REPO):
    """`{label of a row of the limits table: the start of its value cell}`, from the code."""
    quota = json.loads(_read(root, "scripts/ci/submission-limits.json"))
    workflow = ".github/workflows/table-generation-submission.yml"
    stage = _first(root, workflow, r"POLICY_STAGE_TIMEOUT: [^\n]*?\|\| .(\d+).")
    mirror = _first(root, workflow, r"POLICY_MIRROR_TIMEOUT: [^\n]*?\|\| .(\d+).")
    verify = _first(root, workflow, r"name: Verify submission with Lean.*?timeout-minutes: (\d+)")
    publish = _first(root, ".github/workflows/publish-results.yml", r"  publish:.*?timeout-minutes: (\d+)")
    memory = _first(root, "evaluation/export_v2/evidence.py", r"def run_mirror\(.*?cap_gb: float = ([0-9.]+)")
    policy_bytes = int(_number(root, "scripts/ci/policy_source.py", "MAX_BYTES"))
    summary_bytes = int(_number(root, "evaluation/summary_tex.py", "MAX_BYTES"))
    bands = int(_number(root, "evaluation/intake_v2.py", "MAX_POLICY_BANDS"))
    arity = int(_number(root, "evaluation/intake_v2.py", "MAX_FORSHOR_K"))
    openers = int(_number(root, "scripts/ci/policy_source.py", "MAX_ATTRIBUTE_OPENERS"))
    slot = int(_number(root, "scripts/memcap.py", "SLOT_WAIT_DEFAULT"))
    return {
        "`Policy.lean` size": f"{policy_bytes:,} bytes",
        "`summary.tex` size": f"{summary_bytes:,} bytes",
        "Bands in one policy, tested after the build": f"1 to {bands}",
        "`k` of one band, tested after the build": f"2 to {arity}",
        "`@[` openers in one file, counted on the raw text": f"At most {openers}",
        "Hosted checks active for one account": str(quota["active"]),
        "Hosted checks in a rolling hour": str(quota["perHour"]),
        "Hosted checks in a rolling day": str(quota["perDay"]),
        "Hosted check job, all stages together": f"{verify} minutes",
        "Lean time of a band policy, for each stage": f"{stage} seconds",
        "Lean time of a tree, for all Lean stages together": f"{stage} seconds",
        "Mirror replay, all stages together": f"{mirror} seconds",
        "Memory of one mirror replay stage": f"{int(float(memory))} GiB",
        "Wait for a free Lean slot": f"{slot} seconds",
        "Publication job": f"{publish} minutes",
    }


def table_rows(text, title):
    """`{first cell: second cell}` of the table with this title (the bold line `**Table N. title**`)."""
    lines = text.split("\n")
    start = next(i for i, line in enumerate(lines) if re.fullmatch(rf"\*\*Table \d+\. {re.escape(title)}\*\*", line))
    rows = {}
    for line in lines[start + 4:]:
        if not line.startswith("|"):
            break
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]]
        rows[cells[0]] = cells[1]
    return rows


def problems(text, root=REPO):
    """Every way in which `text` (the document) does not match the code."""
    out = []
    code, doc = emitted_ids(root), doc_ids(text)
    out += [f"the code can emit R:{i}, and the document does not name it" for i in sorted(code - doc)]
    out += [f"the document names R:{i}, and the code does not emit it" for i in sorted(doc - code)]
    table = table_rows(text, "Limits")
    for label, value in limits(root).items():
        if label not in table:
            out.append(f"the limits table has no row {label!r}")
        elif not table[label].startswith(value):
            out.append(f"the limits table says {table[label]!r} for {label!r}; the code says {value!r}")
    return out
