#!/usr/bin/env python3
"""Compatible-release parity battery: a compatible release may change the price of a row ONLY if every differing row is
repriced in the same operation, and every other row prices identically. The candidate is any `forshor` binary.

Every ForShor-Rust-priced row of the live epoch is re-run through the release that PRICED it (its `verification.forshorRust`
commit: the epoch's own release, or an earlier compatible release) and through the candidate release, byte-compared with
the edition string normalised. A row whose every request is identical goes to `rows`; a row with any differing request
goes to `reprice`, with its old and new bill per board/delta (from the publisher's own export, old binary vs new). The
starter templates and the leaf/primitive menu are compared against the newest earlier release (`--prev`).

Rows (from the live board's submissions index):
  * native rows (verification.forshorRust without legacyProvenance): the archived verification of the row
    (`submission-results` results/policy-submissions/<id>/verification.json + Submission.policy.json), rebuilt into CLI
    requests by the intake's own builders at the four deltas on every published board, plus every request the
    publisher's exporter sends (with the row's PhaseProduct-entry catalog overlay when it names one);
  * legacy-migrated rows (legacyProvenance): the catalog entry the binary carries (archived head per board) and its
    native re-pricing at the four deltas; an entry missing from the catalogue is rebuilt from its archived Policy.lean.

`--assert-decode` additionally feeds every request of every row to the candidate's `forshor design-tree --json` and
`forshor design-tree --tokens`, and requires both to succeed and to report the same `tokens_sha256`. A row any of whose
requests is refused or disagrees is listed under `undecodable` (and the battery exits 1).

Whole-corpus run (inputs: `submission-results` clone, the live board's submissions index, the catalog; --jobs 4):
    python3 parity_battery.py --subs SUBS_DIR --archive SUBMISSION_RESULTS_DIR \\
        --submissions SUBMISSIONS_JSON --catalog CATALOG_JSON \\
        --release BASELINE_COMMIT=BASELINE_BIN --prev BASELINE_COMMIT \\
        --new CANDIDATE_BIN --new-commit CANDIDATE_LABEL --out REPORT_JSON --jobs 4 --assert-decode
`--new-commit` must differ from every `--release` commit (a row priced by the candidate itself is not compared).
"""
import argparse, collections, glob, hashlib, json, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DELTAS = ["1e-2", "3e-4", "1e-4", "1e-6"]
SCHEMA = "forshor-rust.compatible-release-parity/v3"
ap = argparse.ArgumentParser()
for a in ("subs", "catalog", "submissions", "archive", "new", "new-commit", "prev", "out"):
    ap.add_argument("--" + a, required=True)
ap.add_argument("--release", action="append", required=True, help="COMMIT=BIN of every release that priced a live row")
ap.add_argument("--dashboard")
ap.add_argument("--legacy-src", help="dir of <submissionId>.lean for legacy rows missing from the catalogue")
ap.add_argument("--jobs", type=int, default=4)
ap.add_argument("--assert-decode", action="store_true", help="every request of every row must decode through the candidate's design-tree modes")
ap.add_argument("--target", default="aarch64-apple-darwin")
ap.add_argument("--only-rows", help=argparse.SUPPRESS)       # comma list (debug)
ap.add_argument("--timeout", type=int, default=900)
ap.add_argument("--dump-requests", help=argparse.SUPPRESS)   # dir: write each request (debug)
args = ap.parse_args()
sys.path.insert(0, os.path.join(args.subs, "evaluation", "rust_v2"))
sys.path.insert(0, os.path.join(args.subs, "scripts", "ci"))
sys.dont_write_bytecode = True
import intake_rust as ir, export_site_v2 as ex, epoch_rust  # noqa: E402
import pp_entry  # noqa: E402

def sha_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()

def prov(b):
    return json.loads(subprocess.run([b, "--provenance"], capture_output=True, check=True).stdout)

REL = {}
for spec in args.release:
    c, b = spec.split("=", 1)
    p = prov(b)
    REL[c] = {"bin": b, "version": p["version"], "edition": p["edition"], "binarySha256": sha_file(b)}
NEWP = prov(args.new)
NEW = {"bin": args.new, "version": NEWP["version"], "edition": NEWP["edition"], "binarySha256": sha_file(args.new)}
assert args.prev in REL, "--prev must be one of --release"
EDITIONS = {r["edition"] for r in REL.values()} | {NEW["edition"]}

reqs = {}      # tag -> (request, baseline commit, catalog path or None)
owner = {}     # tag -> row id / "tpl:..." / "menu" / "new" / "qs:..."

def uses_quotient_stream(req):
    m = req.get("multiplier") if isinstance(req, dict) else None
    name = m.get("topology") if isinstance(m, dict) else m
    return isinstance(name, str) and (name.startswith("quotient") or name == "quotientStream")

def add(tag, req, who, base, cat=None):
    if uses_quotient_stream(req) and (who.startswith("tpl:") or who == "menu"):
        who = "qs:" + who
    reqs[tag] = (req, base, cat); owner[tag] = who

def from_sub(tag, sub, boards, who, base, cat=None):
    for b in boards:
        for d in DELTAS:
            if sub.get("board") == "compose":
                shave = any(isinstance(m, dict) and m.get("overflow") == "shave" for m in sub.get("modules", {}).values())
            else:
                shave = (sub.get("request") or {}).get("overflow") == "shave"
            try:
                add(f"{tag}|{b}|{d}", ir._build_cli_request(sub, b, d, is_shave=shave), who, base, cat)
            except Exception as e:  # a builder refusal is compared too (both sides get the same marker)
                add(f"{tag}|{b}|{d}|ERR", {"_build_error": str(e)}, who, base, cat)

index = json.load(open(args.submissions))
rows = index["submissions"]
only = set(args.only_rows.split(",")) if args.only_rows else None
catalog = {e["id"]: e for e in json.load(open(args.catalog))}
ARCH = Path(args.archive)
work = Path(tempfile.mkdtemp(prefix="parity-"))
row_meta, uncovered = {}, []
for e in rows:
    rid = e["id"]
    if only and rid not in only:
        continue
    fr = (e.get("verification") or {}).get("forshorRust")
    if not fr:
        uncovered.append({"rowId": rid, "why": "not ForShor-Rust-priced"}); continue
    base = fr.get("commit")
    if base not in REL:
        uncovered.append({"rowId": rid, "why": f"priced by ForShor-Rust {base}, which the battery was not given"}); continue
    if base == args.new_commit:
        uncovered.append({"rowId": rid, "why": "priced by the candidate release itself"}); continue
    lp = fr.get("legacyProvenance")
    if lp:
        ce = catalog.get(lp["submissionId"])
        if ce is None:
            src = os.path.join(args.legacy_src or "", f"{lp['submissionId']}.lean")
            if not (args.legacy_src and os.path.isfile(src)):
                src = str(ARCH / "results/policy-submissions" / lp["submissionId"] / "Policy.lean")
            if not os.path.isfile(src):
                uncovered.append({"rowId": rid, "why": f"legacy entry {lp['submissionId']} is not in the binary's catalog "
                                  "and its archived Policy.lean was not found"}); continue
            import legacy_lean_bridge as lb  # noqa: E402
            doc = ir.validate_submission_doc(lb.translate_lean_source(open(src, encoding="utf-8").read()))
            row_meta[rid] = {"kind": "legacy-archive", "boards": e["boards"], "policyLeanSha256": sha_file(src), "pricedBy": base}
            from_sub(f"row:{rid}", doc, e["boards"], rid, base)
            continue
        row_meta[rid] = {"kind": "legacy", "boards": e["boards"], "catalogId": ce["id"], "pricedBy": base}
        for b in ce["prices"]:
            add(f"row:{rid}|head|{b}", {"board": b, "head": ce["id"]}, rid, base)
            for d in DELTAS:
                r = {"board": b, "request": ce["request"], "delta": d,
                     "submitted": ce["submitted"] if b == "full" else
                     {k: v for k, v in ce["submitted"].items() if k in ("submitted_phase_leaf", "submitted_primitive")}}
                if b == "full":
                    if ce.get("parent"): r["phaseProductEntry"] = ce["parent"]
                    else: r["experiment"] = True
                add(f"row:{rid}|native|{b}|{d}", r, rid, base)
        continue
    folder = ARCH / "results/policy-submissions" / rid
    try:
        v = json.loads((folder / "verification.json").read_text(encoding="utf-8"))
        src_text = (folder / "Submission.policy.json").read_text(encoding="utf-8")
    except OSError:
        uncovered.append({"rowId": rid, "why": "no archived verification"}); continue
    if hashlib.sha256(src_text.encode("utf-8")).hexdigest() != v.get("sourceSha256"):
        uncovered.append({"rowId": rid, "why": "archived source does not match its verification"}); continue
    sub = v["canonicalSubmission"]
    cdir = work / rid[:12]; cdir.mkdir(parents=True, exist_ok=True)
    cat = pp_entry.archive_catalog(ARCH, src_text, Path(REL[base]["bin"]), cdir / "pp-entry-catalog.json", is_json=True)
    row_meta[rid] = {"kind": "native", "boards": e["boards"], "pricedBy": base, "sourceText": src_text,
                     "publishedInputSha256": fr["inputSha256"], "verifiedInputSha256": v["forshorRust"]["inputSha256"],
                     "recordedBills": v.get("bills") or {}, "catalog": str(cat) if cat else None,
                     "pullRequestUrl": e.get("pullRequestUrl"),
                     "login": (e.get("contributors") or [{}])[0].get("githubLogin")}
    from_sub(f"row:{rid}", sub, v.get("boards") or [sub["board"]], rid, base, str(cat) if cat else None)

MODEL = epoch_rust.forshor_rust_model(epoch_rust.load_pin(os.path.join(args.subs, "evaluation/rust_v2/forshor-rust.pin.json")))
pub_docs = {}

def export_with(binary, rid, re_sub, sink, cat):
    def cap(b, payload, catalog_path=None, timeout=900):
        sink.append(payload)
        return ex.run_forshor_clean(b, payload, catalog_path, timeout=timeout)
    pub, _ = ex.export_publish_request(re_sub, Path(binary), mode_profile="rust_v21", head_sha=rid,
                                       primitive_from=re_sub.get("phaseProductEntry"), model=MODEL, runner=cap,
                                       catalog_path=Path(cat) if cat else None,
                                       submitted_at="2026-12-25T00:00:00Z", evaluated_at="2026-12-25T00:00:00Z")
    return pub

for rid, m in list(row_meta.items()):
    if m["kind"] != "native":
        continue
    re_sub = ir.parse_strict_submission_json(m["sourceText"].encode("utf-8"))
    sink = []
    try:
        pub_docs[rid] = export_with(REL[m["pricedBy"]]["bin"], rid, re_sub, sink, m["catalog"])
    except Exception as e:
        m["publisherError"] = str(e)[:300]
    m["publisherRequests"] = len(sink)
    for i, payload in enumerate(sink):
        add(f"row:{rid}|publisher|{i:03d}", payload, rid, m["pricedBy"], m["catalog"])

for t in sorted(glob.glob(os.path.join(args.subs, "evaluation/starter/pack/templates/*.json"))):
    if only:
        break
    name = os.path.basename(t)
    try:
        sub = ir.parse_strict_submission_json(open(t, "rb").read())
    except Exception:
        sub = json.load(open(t))
    b = sub.get("board")
    from_sub(f"tpl:{name}", sub, ["pp", "full"] if b == "pp" else [b if b != "compose" else "full"], f"tpl:{name}", args.prev)

here = os.path.dirname(os.path.abspath(__file__))
pp = json.load(open(os.path.join(here, "data", "parity_pp_request.json")))["request"]
ptp = json.load(open(os.path.join(here, "data", "parity_ptp_request.json")))["request"]
L = lambda **k: {"submitted_phase_leaf": {"schema": "forshor.phase-leaf/v1", **k}}
P = lambda scope, be: {"submitted_primitive": {"schema": "forshor.primitive-selection/v1", "scope": scope, "backend": be}}
MENU = [{}, L(form="uniform"), L(form="signed_product"), L(form="rotations", method="fallback"),
        L(form="rotations", method="mixed_fallback"), L(form="rotations", method="direct"), L(form="cma", max_error="1e-3"),
        L(form="adaptive_b3"), L(form="signed"), L(form="nope"), L(form="hwp", r_cap=0),
        L(form="load_free_leaf_p", catalyst_bits=32, mixed_rounding=True, fresh_rng=False),
        L(form="hwp"), L(form="hwp", r_cap=8, measured_uncompute=True),
        L(form="load_free_leaf_p", catalyst_bits=32, mixed_rounding=False, fresh_rng=True),
        L(form="load_free_leaf_p", catalyst_bits=32, mixed_rounding=True, fresh_rng=True)]
for board, request in ((("pp", pp), ("ptp", ptp), ("full", pp)) if not only else ()):
    scope = board if board != "full" else "pp"
    for i, sub in enumerate(MENU + [P(scope, "catalytic-b2"), P(scope, "adaptive-b3")]):
        for d in DELTAS:
            r = {"board": board, "request": request, "submitted": sub, "delta": d}
            if board == "full":
                r["experiment"] = True
            add(f"menu|{board}|{i}|{json.dumps(sub, sort_keys=True)}|{d}", r, "menu", args.prev)

_HEX64 = re.compile(r"[0-9a-f]{64}")
BLANKED = collections.Counter()

def _blank_editions(o):
    """An `edition` value in a reply that is a 64-hex digest or a known provenance edition is a per-binary string and is
    normalised like the provenance one (the compose and full boards report their own edition digest). Others are kept."""
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if k == "edition" and isinstance(v, str) and (v in EDITIONS or _HEX64.fullmatch(v)):
                BLANKED["edition"] += 1
                out[k] = "<E>"
            else:
                out[k] = _blank_editions(v)
        return out
    if isinstance(o, list):
        return [_blank_editions(v) for v in o]
    return o

def norm(x):
    if isinstance(x, dict) and isinstance(x.get("out"), str):
        try:
            x = {**x, "out": json.dumps(_blank_editions(json.loads(x["out"])), sort_keys=True)}
        except ValueError:
            pass
    s = json.dumps(x)
    for e in EDITIONS:
        s = s.replace(e, "<E>")
    return s

def call(binary, req, cat):
    if "_build_error" in req:
        return {"build_error": req["_build_error"]}
    cmd = [binary, "--clean", "--envelope-v2"] + (["--catalog", cat] if cat else [])
    p = subprocess.run(cmd, input=(ex.canonical_json(req) + "\n").encode(), capture_output=True, timeout=args.timeout)
    return {"rc": p.returncode, "out": p.stdout.decode(), "err": p.stderr.decode()[:400]}

def job(item):
    tag, (req, base, cat) = item
    if args.dump_requests:
        os.makedirs(args.dump_requests, exist_ok=True)
        json.dump({"req": req, "cat": cat}, open(os.path.join(args.dump_requests, hashlib.sha256(tag.encode()).hexdigest()[:16] + ".json"), "w"))
        open(os.path.join(args.dump_requests, "index.tsv"), "a").write(hashlib.sha256(tag.encode()).hexdigest()[:16] + "\t" + tag + "\n")
    a, b = call(REL[base]["bin"], req, cat), call(args.new, req, cat)
    return tag, norm(a) == norm(b), a, b

res = {}
with ThreadPoolExecutor(args.jobs) as pool:
    for tag, same, a, b in pool.map(job, sorted(reqs.items())):
        res[tag] = (same, a, b)

def decode_row_requests(item):
    """Candidate `design-tree --json` and `--tokens` on one request: None when both succeed with one tokens_sha256."""
    tag, (req, base, cat) = item
    if "_build_error" in req:
        return tag, None
    stdin = (ex.canonical_json(req) + "\n").encode()
    docs = []
    for flag in ("--json", "--tokens"):
        try:
            cmd = [args.new, "design-tree", flag] + (["--catalog", cat] if cat else [])
            p = subprocess.run(cmd, input=stdin, capture_output=True, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            return tag, {"code": "no_reply", "flag": flag, "rc": "timeout"}
        try:
            docs.append(json.loads(p.stdout.decode()))
        except ValueError:
            return tag, {"code": "no_reply", "flag": flag, "rc": p.returncode}
    for flag, d in zip(("--json", "--tokens"), docs):
        if d.get("ok") is not True:
            ref = d.get("refusal") if isinstance(d.get("refusal"), dict) else {}
            return tag, {"code": ref.get("code") or d.get("reason"), "flag": flag}
    if docs[0].get("tokens_sha256") != docs[1].get("tokens_sha256"):
        return tag, {"code": "tokens_sha256_mismatch", "flag": "--json/--tokens"}
    return tag, None

def route_of(item):
    """Candidate `design-tree --route` on one request: how the design pricer answers it (fold, census or refused)."""
    tag, (req, base, cat) = item
    if "_build_error" in req:
        return "unbuilt"
    stdin = (ex.canonical_json(req) + "\n").encode()
    try:
        cmd = [args.new, "design-tree", "--route"] + (["--catalog", cat] if cat else [])
        p = subprocess.run(cmd, input=stdin, capture_output=True, timeout=args.timeout)
        d = json.loads(p.stdout.decode())
    except (subprocess.TimeoutExpired, ValueError):
        return "no_reply"
    if d.get("ok") is True:
        return "fold" if d.get("route") == "fold" else "census:" + str(d.get("code"))
    ref = d.get("refusal") if isinstance(d.get("refusal"), dict) else {}
    return "refused:" + str(ref.get("code") or d.get("reason"))

fold_coverage = None
if args.assert_decode:
    with ThreadPoolExecutor(args.jobs) as pool:
        fold_coverage = dict(sorted(collections.Counter(
            pool.map(route_of, sorted((t, reqs[t]) for t in reqs if owner[t] in row_meta))).items()))

undecodable = []
if args.assert_decode:
    todo = sorted((t, reqs[t]) for t in reqs if owner[t] in row_meta)
    bad = collections.defaultdict(dict)
    with ThreadPoolExecutor(args.jobs) as pool:
        for tag, why in pool.map(decode_row_requests, todo):
            if why:
                bad[owner[tag]][tag] = why
    for rid in sorted(bad):
        codes = sorted({w["code"] for w in bad[rid].values()})
        undecodable.append({"rowId": rid, "requests": len(bad[rid]), "codes": codes, "firstTag": min(bad[rid])})

def env(x):
    try:
        return json.loads(x["out"])
    except Exception:
        return {}

def board_bills(doc):
    """{board/delta: {Q, T}} of a forshor.publish/v2 request: the rows the publisher would show."""
    out = {}
    for p in (doc or {}).get("priced") or []:
        row = p.get("row") or {}
        out[f"{p.get('board')}/{p.get('delta')}"] = {"Q": row.get("qubits"), "T": row.get("T")}
    return out

def rel_key(c):
    return f"{c}:{REL[c]['edition']}"

def price_of(x):
    """What a reply prices: the bill (Q, Q_disjoint, T, T_num, T_den), or the refusal's state and reason."""
    if "build_error" in x:
        return ["build_error"]
    e = env(x)
    if not e:
        return ["no_reply", x.get("rc")]
    if e.get("ok") is not True:
        ref = e.get("refusal") if isinstance(e.get("refusal"), dict) else {}
        return ["refused", e.get("state"), e.get("reason"), ref.get("reason"), e.get("code")]
    r = e.get("result")
    if not isinstance(r, dict):
        return ["no_result"]
    try:
        b = ir._extract_bill_metrics(r)
    except Exception:
        return ["unparsed"]
    return ["priced", b.get("Q"), b.get("Q_disjoint"), b.get("T"), b.get("T_num"), b.get("T_den")]

def flat(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from flat(v, p + "/" + k)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from flat(v, p + f"[{i}]")
    else:
        yield p, o

def doc_diff_paths(a, b):
    fa, fb = dict(flat(a)), dict(flat(b))
    return sorted(k for k in set(fa) | set(fb) if fa.get(k) != fb.get(k))

per_row, reprice = collections.OrderedDict(), collections.OrderedDict()
price_diff_tags = set()
for rid, m in row_meta.items():
    tags = [t for t in res if owner[t] == rid]
    d = [t for t in tags if not res[t][0]]
    pd = [t for t in d if price_of(res[t][1]) != price_of(res[t][2])]
    price_diff_tags.update(pd)
    ent = {"kind": m["kind"], "boards": m["boards"], "pricedBy": rel_key(m["pricedBy"]), "requests": len(tags),
           "differing": len(d), "priceDiffering": len(pd), "accepted": sum(env(res[t][2]).get("ok") is True for t in tags)}
    if m["kind"] == "legacy":
        ent["catalogId"] = m["catalogId"]
    elif m["kind"] == "legacy-archive":
        ent["policyLeanSha256"] = m["policyLeanSha256"]
    else:
        shas = {env(res[t][2]).get("input_sha256") for t in tags}
        ent["verifiedInputReproduced"] = m["verifiedInputSha256"] in shas
        ent["publishedInputReproduced"] = m["publishedInputSha256"] in shas
        checks = []
        for key, bill in m["recordedBills"].items():
            bd, dl = key.split("/")
            cands = [t for t in tags if t.endswith(f"|{dl}") and (f"|{bd}|" in t or (bd == "full" and "|compose|" in t))] + \
                    [t for t in tags if "|publisher|" in t]
            got = []
            for t in cands:
                r = env(res[t][1]).get("result")
                if isinstance(r, dict):
                    try:
                        got.append(ir._extract_bill_metrics(r))
                    except Exception:
                        pass
            checks.append(any(all(g.get(k) == bill.get(k) for k in ("Q", "T", "T_num", "T_den")) for g in got))
        ent["recordedBillsReproduced"] = f"{sum(checks)}/{len(checks)}"
        ent["publisherRequests"] = m.get("publisherRequests")
        if m.get("publisherError"):
            ent["publisherError"] = m["publisherError"]
        if m.get("catalog"):
            ent["ppEntryCatalog"] = True
    ob = nb = None
    if rid in pub_docs:
        m2 = row_meta[rid]
        re_sub = ir.parse_strict_submission_json(m2["sourceText"].encode("utf-8"))
        ob = board_bills(pub_docs[rid])
        try:
            doc_new = export_with(args.new, rid, re_sub, [], m2["catalog"])
            ent["publishRequestIdentical"] = json.dumps(pub_docs[rid], sort_keys=True) == json.dumps(doc_new, sort_keys=True)
            nb = board_bills(doc_new)
            if not ent["publishRequestIdentical"]:
                ent["publishRequestDiffers"] = doc_diff_paths(pub_docs[rid], doc_new)[:12]
        except Exception as e:
            ent["publishRequestIdentical"] = False
            ent["refusedByCandidate"] = str(e)[:400]
        ent["publishedPriceIdentical"] = nb is not None and ob == nb
    elif m["kind"] == "native":
        ent["publishedPriceIdentical"] = False      # the publisher's export did not run under the old release
    ent["priceIdentical"] = not pd and (m["kind"] != "native" or ent.get("publishedPriceIdentical") is True)
    ent["replyIdentical"] = not d
    if d:
        ent["differingTags"] = d[:20]
    if not ent["priceIdentical"]:
        ent["bills"] = {k: {"old": (ob or {}).get(k), "new": (nb or {}).get(k)} for k in sorted(set(ob or {}) | set(nb or {}))}
        if ent.get("refusedByCandidate"):
            for k in ent["bills"]:
                ent["bills"][k]["new"] = {"refused": ent["refusedByCandidate"].split(":", 1)[0]}
        ent["pullRequestUrl"] = m.get("pullRequestUrl"); ent["login"] = m.get("login")
        reprice[rid] = ent
    else:
        per_row[rid] = ent

groups = collections.Counter(); gdiff = collections.Counter()
for t, (same, a, b) in res.items():
    o = owner[t]
    g = "quotientStream" if o.startswith("qs:") else "tpl" if o.startswith("tpl:") else o if o == "menu" else \
        ("reprice" if o in reprice else "row")
    groups[g] += 1; gdiff[g] += 0 if same else 1
existing = [t for t in res if not owner[t].startswith("qs:") and owner[t] not in reprice]
diff_existing = sorted(t for t in existing if not res[t][0])
price_diff_existing = sorted(t for t in existing if price_of(res[t][1]) != price_of(res[t][2]))
qs = sorted(t for t in res if owner[t].startswith("qs:"))
row_qs = sorted(t for t in res if owner[t] in row_meta and uses_quotient_stream(reqs[t][0]))
targets_rel = {rel_key(c): {"version": r["version"], "edition": r["edition"], "binarySha256": r["binarySha256"]} for c, r in REL.items()}
report = {
    "schema": SCHEMA,
    "epoch": index.get("publication", {}).get("epoch"),
    "rule": "compatible-release rule: every request of every ForShor-Rust-priced row of the epoch "
            "(native rows: archived canonical submission at 4 deltas on every published board, rebuilt by the intake, and "
            "every request the publisher sends; legacy-migrated rows: archived head + native re-pricing at 4 deltas) through "
            "the release that priced the row and the candidate; every starter template and the leaf/primitive menu through "
            "the newest earlier release and the candidate. `forshor --clean --envelope-v2` replies compared byte for byte, "
            "edition strings normalised. A row with any differing request is listed in `reprice` with its old and new bill "
            "per board/delta and must be re-priced in the same operation; every other row and every other request is "
            "identical (dQ = dToffoli+And = dRot = dT = 0)",
    "baselines": targets_rel,
    "prev": rel_key(args.prev),
    "new": {"version": NEW["version"], "edition": NEW["edition"], "binarySha256": NEW["binarySha256"], "commit": args.new_commit,
            "target": args.target},
    "board": {"dashboardSha256": sha_file(args.dashboard) if args.dashboard else None,
              "submissionsSha256": sha_file(args.submissions), "rows": len(rows),
              "rustRows": sorted(e["id"] for e in rows if (e.get("verification") or {}).get("forshorRust")
                                 and (not only or e["id"] in only))},
    "rows": per_row,
    "reprice": reprice,
    "uncovered": uncovered,
    "undecodable": undecodable,
    "assertDecode": args.assert_decode,
    "foldCoverage": fold_coverage,
    "editionKeysNormalised": BLANKED["edition"],
    "existing": {"requests": len(existing), "differing": len(diff_existing), "priceDiffering": len(price_diff_existing),
                 "priceDifferingTags": price_diff_existing[:50],
                 "byGroup": {k: groups[k] for k in sorted(groups) if k not in ("quotientStream", "reprice")},
                 "differingTags": diff_existing[:50]},
    "repriceRequests": {"requests": groups["reprice"], "differing": gdiff["reprice"],
                        "priceDiffering": sum(1 for t in price_diff_tags if owner[t] in reprice)},
    "quotientStream": {"requests": len(qs), "differing": sum(not res[t][0] for t in qs), "rowRequests": len(row_qs)},
    "intake": {"intakeRustSha256": sha_file(os.path.join(args.subs, "evaluation/rust_v2/intake_rust.py")),
               "exportSiteV2Sha256": sha_file(os.path.join(args.subs, "evaluation/rust_v2/export_site_v2.py"))},
}
json.dump(report, open(args.out, "w"), indent=1, sort_keys=True)
json.dump({t: {"old": a, "new": b} for t, (s, a, b) in res.items() if not s}, open(args.out + ".diffs.json", "w"), indent=1)
print(json.dumps({"rows": len(rows), "identical": len(per_row), "reprice": len(reprice), "uncovered": len(uncovered),
                  "existing": report["existing"]["requests"], "existing_differing": len(diff_existing),
                  "existing_price_differing": len(price_diff_existing),
                  "byGroup": report["existing"]["byGroup"], "repriceRequests": report["repriceRequests"],
                  "quotientStream": report["quotientStream"]}))
for rid, ent in reprice.items():
    print("REPRICE", rid[:10], (ent.get("pullRequestUrl") or "").rsplit("/", 1)[-1], ent.get("login"), ent["pricedBy"][:8],
          json.dumps(ent["bills"]))
for rid, ent in per_row.items():
    if not ent["replyIdentical"] or (ent["kind"] == "native" and not (ent.get("verifiedInputReproduced") and ent.get("publishedInputReproduced"))):
        print("PRICE-IDENTICAL-BUT", rid[:10], {k: ent.get(k) for k in ("differing", "publishRequestIdentical", "publishRequestDiffers",
              "verifiedInputReproduced", "publishedInputReproduced", "recordedBillsReproduced")})
if fold_coverage is not None:
    print("FOLD-COVERAGE", json.dumps(fold_coverage))
if undecodable:
    print("UNDECODABLE", len(undecodable), "rows")
    sys.exit(1)
