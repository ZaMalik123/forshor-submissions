"""The README, AGENTS.md and the docs describe this repository as it is: links resolve, named paths exist, nothing from the table-generator route's README or a
maintainer's workstation appears in the participant-facing files, the rules that keep the live epoch intact are written down, the verification identity inventory
equals `verification_identity.INPUTS`, and no document carries a private note (a dated log, an audit or finding id, a decision label)."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = [ROOT / n for n in ("README.md", "AGENTS.md", "PROVENANCE.md")] + sorted((ROOT / "docs").glob("*.md"))
PARTICIPANT_FACING = [ROOT / "README.md", ROOT / "AGENTS.md"]
FORBIDDEN = re.compile(r"ShorTableOptimization|sto_site|PLAN_v2|/Users/|/home/joshua|JMC_NOTES|VerifiedQC|ForShor's|the pinned public ForShor")
NOT_IN_THE_REPOSITORY = {"TableGeneration/Submission/summary.tex"}   # the optional file a participant adds
PATH_ROOTS = ("TableGeneration", "scripts", "evaluation", "docs", "leaderboard", "policies", ".github")

#: The private working-records tree. No path under either prefix exists in this repository, so any
#: mention of one is a citation of a private coordinate rather than a reference to anything here.
#: The sweep below reads every tracked text file, not only the documents.
PRIVATE_PATHS = re.compile(r"ForShor_Integration/|readiness/pre-push/")
#: The private site repository's own name. The README rule above forbids it in the participant files;
#: this forbids it in code too.
PRIVATE_REPOSITORY = re.compile(r"forshor-site")
#: Files whose private strings are LOAD-BEARING, so removing them would disable a guard or break a
#: tool rather than close a leak. This file and evaluation/starter/test_pack_docs.py are the two
#: must-not-ship lists: these patterns are what they forbid, so scrubbing them disables the scrub.
#: scripts/backups/backup.py names both repositories because it genuinely backs both up -- a
#: functional reference, not a description of the private side's internals.
PRIVATE_PATHS_ALLOWED = {"scripts/ci/test_docs.py"}
PRIVATE_REPOSITORY_ALLOWED = {"scripts/ci/test_docs.py", "evaluation/starter/test_pack_docs.py",
                              "scripts/backups/backup.py"}
#: evaluation/engine/ is the epoch-locked vendored engine: no scrub may edit it, so it is not swept.
UNSWEPT_PREFIXES = ("evaluation/engine/",)
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".olean", ".ico", ".woff", ".woff2"}


#: Internal audit codes that must never reach a participant: finding ids, check ids, gate ids,
#: negative-control ids, combined forms, bridge labels, a bare B<n> used as a code
#: (before " violation" / " refusal" or a slash), a work-stream tag, work-stream names and the old product name.
AUDIT_CODE = re.compile(
    r"\b(?:F" + r"-0[0-9]|L[0-9]-[A-Z][0-9]+|CL-[0-9]+|L-[0-9]+|G[1-6]|NC-" + r"Q" + r"2-[0-9]+|Verus [BC][0-9L-]+)\b"
    r"|\bB[0-9]+(?=/|\s+(?:violation|refusal|bridge)\b)|(?<![A-Za-z])W[0-9]+ |(?<![A-Za-z])(?i:wa" + r"ve)[0-9]|(?i:forsh" + r"or2)")
#: A rule number in a code comment of the pack is a private coordinate; the pack's own documents cite rule numbers as part of their text, so this applies to `.py` files only.
PACK_CODE_ONLY = re.compile(r"\bRULE-[0-9]+\b")
PACK = ROOT / "evaluation" / "starter" / "pack"
PACK_SKIPPED_SUFFIXES = {".zip", ".pyc", ".gz", ".png", ".jpg", ".pdf"}


def audit_code_hits(pack):
    """The files of `pack` whose name or text matches AUDIT_CODE, as (relative name, matched text) pairs."""
    hits = []
    for f in sorted(Path(pack).rglob("*")):
        if not f.is_file() or f.suffix in PACK_SKIPPED_SUFFIXES:
            continue
        rel = str(f.relative_to(pack))
        for where in (rel, f.read_text(encoding="utf-8", errors="ignore")):
            m = AUDIT_CODE.search(where) or (PACK_CODE_ONLY.search(where) if f.suffix == ".py" else None)
            if m:
                hits.append((rel, m.group(0)))
                break
    return hits


def read(path):
    return path.read_text(encoding="utf-8")


class Docs(unittest.TestCase):
    def test_every_relative_link_resolves(self):
        for doc in DOCS:
            for target in re.findall(r"\]\(([^)\s]+)\)", read(doc)):
                if re.match(r"(https?:|mailto:|#)", target):
                    continue
                self.assertTrue((doc.parent / target.split("#")[0]).exists(), f"{doc.relative_to(ROOT)} links to {target}")

    def test_paths_in_backticks_exist_in_the_participant_facing_files(self):
        for doc in PARTICIPANT_FACING:
            for path in re.findall(r"`((?:%s)/[A-Za-z0-9_./-]*[A-Za-z0-9_])/?`" % "|".join(PATH_ROOTS), read(doc)):
                if "<" in path or "NN" in path or path in NOT_IN_THE_REPOSITORY:
                    continue
                self.assertTrue((ROOT / path).exists(), f"{doc.name}: {path} exists")

    def test_the_participant_facing_files_name_no_workstation_no_old_route_and_no_library_repository(self):
        for doc in PARTICIPANT_FACING:
            m = FORBIDDEN.search(read(doc))
            self.assertIsNone(m, f"{doc.name} contains {m and m.group(0)!r}")

    def test_no_tracked_file_cites_a_private_coordinate(self):
        """Every tracked text file, not just the documents.

        The document rules above read README.md, AGENTS.md, PROVENANCE.md and docs/*.md and nothing else; this one reads code and tests too.

        NON-VACUITY FIRST. A sweep that reports nothing may be a sweep that cannot match, so both
        patterns are driven against a string known to contain them before any file is read, and the
        number of files actually read is asserted at the end. Without those two the test would pass
        just as happily with a broken regex or an empty file list.
        """
        self.assertRegex("x/ForShor_Integration/readiness/pre-push/NOTE.md", PRIVATE_PATHS)
        self.assertRegex("zapatacomputing/forshor-site", PRIVATE_REPOSITORY)
        tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, text=True).split("\0")
        read_count = 0
        for rel in filter(None, tracked):
            if rel.startswith(UNSWEPT_PREFIXES) or Path(rel).suffix in BINARY_SUFFIXES:
                continue
            try:
                text = (ROOT / rel).read_text(encoding="utf-8")
            except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
                continue
            read_count += 1
            if rel not in PRIVATE_PATHS_ALLOWED:
                hit = PRIVATE_PATHS.search(text)
                self.assertIsNone(hit, f"{rel} cites the private working-records tree: {hit and hit.group(0)!r}")
            if rel not in PRIVATE_REPOSITORY_ALLOWED:
                hit = PRIVATE_REPOSITORY.search(text)
                self.assertIsNone(hit, f"{rel} names the private site repository: {hit and hit.group(0)!r}")
        self.assertGreater(read_count, 200, "the sweep read almost nothing, so it proves almost nothing")

    def test_no_document_carries_a_private_note(self):
        """A document states the rule as it is now, for a participant or a contributor: no dated log entry, no audit or finding id, no decision label, no history."""
        private = re.compile(r"\b20\d\d-\d\d-\d\d\b|\bOption [A-Z]\b|by decision|Resource_Lab|\b[A-Z]-\d\d\b|\bused to\b|\bwe (?:changed|used)\b|APPLY_PLAN|the maintainer decided")
        self.assertRegex("Option R, 2026-12-05, D-07, by decision", private)
        documents = list(DOCS) + [ROOT / n for n in (
            "evaluation/INTAKE_FOR_CI.md", "evaluation/export_v2/README.md", "evaluation/starter/README.md", "evaluation/starter/pack/README.md",
            "evaluation/starter/pack/SUBMISSION_FORMAT.md", "evaluation/starter/pack/SKILL.md", "evaluation/starter/pack/AGENT_RULES.md", "evaluation/starter/pack/harness/LEAN_CHECKS.md",
            "evaluation/starter/pack/examples/README.md", "evaluation/estimator/tcost/README.md")]
        for doc in documents:
            if doc.name == "PROVENANCE.md":
                continue                      # a frozen record of where this repository started
            hit = private.search(read(doc))
            self.assertIsNone(hit, f"{doc.relative_to(ROOT)} carries a private note: {hit and hit.group(0)!r}")

    def test_the_documents_use_the_participant_wording_of_the_four_classes(self):
        for doc in (ROOT / "docs/CLI.md", ROOT / "docs/TREE_SUBMISSIONS.md"):
            text = read(doc)
            for needle in ("Rejected: proof check failed", "Verification stopped (deterministic)", "Verification could not complete"):
                self.assertIn(needle, text, f"{doc.name} does not say {needle!r}")
        for doc in DOCS:
            text = read(doc)
            for title in ("**Proof check failed**", "**Submission not accepted**", '"Proof check failed"', '"Submission not accepted"'):
                self.assertNotIn(title, text, f"{doc.name} uses a comment title without the `Rejected:` prefix: {title}")

    def test_readme_is_short_and_has_what_a_participant_needs(self):
        text = read(ROOT / "README.md")
        self.assertLessEqual(len(text.splitlines()), 150)
        for needle in ("./forshor setup", "./forshor check", "./forshor submit", "TableGeneration/Submission/Policy.lean", "namespace PolicySubmission",
                       "namespace PTPPolicySubmission", "summary.tex", "docs/OPERATIONS.md", "BENCHMARK.md", "leaderboard/", "https://forshor.ai", "PROVENANCE.md"):
            self.assertIn(needle, text)
        self.assertNotIn("Interim fork", text)
        self.assertNotRegex(text, r"linear\.app|MIS-\d+|QP-\d+|forshor-site")

    def test_agents_writes_down_the_rules_that_keep_the_live_epoch_and_the_caches_intact(self):
        text = read(ROOT / "AGENTS.md")
        for needle in ("evaluation/engine", "new epoch", "canon.epoch_of(epoch.model_of())", "evaluation/export_v2/evidence-archive", "submission-results",
                       "TableGeneration/", "evaluation/policy-trees.json", "scripts/leaderboard.py", "docs/POLICY_CI.md", "Policy.lean", "summary.tex"):
            self.assertIn(needle, text)

    def test_agents_lists_exactly_the_verification_identity_inputs(self):
        """Rule 5 of AGENTS.md names the paths `verification_identity.INPUTS` fingerprints: the same set, so that a contributor learns from the document
        which changes make an already verified head be verified again."""
        import sys
        sys.path.insert(0, str(ROOT / "scripts" / "ci"))
        import verification_identity
        text = read(ROOT / "AGENTS.md")
        start = text.index("5. **The verification identity**")
        block = text[start:text.index("\n\n", start)]
        listed = block[block.index("fingerprints"):block.index("Changing any of them")]
        named = {token.rstrip("/") for token in re.findall(r"`([A-Za-z0-9_./-]+)`", listed)}
        self.assertEqual(named, {path.rstrip("/") for path in verification_identity.INPUTS})

    def test_agent_rules_name_every_refusal_id_and_every_limit_of_the_code(self):
        """`pack/AGENT_RULES.md` lists each `R:` id that the source gate, the intake and the export can emit, and no other id; its limits table equals the constants of the code."""
        import sys
        sys.path.insert(0, str(ROOT / "evaluation" / "starter"))
        import agent_rules_check
        text = read(ROOT / agent_rules_check.DOC)
        self.assertEqual(agent_rules_check.problems(text, ROOT), [])
        # The check itself: it must notice a missing id, a made-up id and a changed limit.
        code = sorted(agent_rules_check.emitted_ids(ROOT))
        self.assertGreater(len(code), 100)
        self.assertTrue(agent_rules_check.problems(text.replace(f"`R:{code[0]}`", "`R:none`"), ROOT))
        self.assertTrue(agent_rules_check.problems(text + "\n`R:made-up-id`\n", ROOT))
        self.assertTrue(agent_rules_check.problems(text.replace("| 1,000,000 bytes |", "| 999,999 bytes |"), ROOT))
        self.assertTrue(agent_rules_check.problems(text.replace("at 1,000,000 bytes or less", "at 900,000 bytes or less"), ROOT))
        self.assertTrue(agent_rules_check.problems(text.replace("| `Verification out of date` |", "| `Verification is old` |"), ROOT))
        self.assertTrue(agent_rules_check.problems(text.replace("not proved in Lean for this policy.`", "proved in Lean for this policy.`"), ROOT))
        for title in ("Submission accepted and published", "Superseded submission", "Publication reporting needs recovery", "Not run: verification did not pass"):
            self.assertTrue(agent_rules_check.problems(text.replace(f"| `{title}` |", "| `Other title` |"), ROOT), title)
        self.assertTrue(agent_rules_check.problems(text.replace("approve the GitHub Actions run.", "approve the run."), ROOT))
        self.assertTrue(agent_rules_check.problems(text.replace("The local message of `./forshor check` starts with `ForShor: <python> <path>/policy_source.py failed.`", "The local message of `./forshor check` starts with `Rejected:`"), ROOT))

    def test_audit_code_matcher_flags_internal_literals(self):
        """Negative control: synthetic internal strings, one per code family, must all be flagged, and a clean sentence must not be."""
        for literal in ("F-" + "02 violation: a rule was broken", "NC-Q" + "2-5 refusal: something", "G" + "5 invariant: a value is too small",
                        "uses wa" + "ve1 helpers", "see forsh" + "or2/v1", "CL-" + "13 violation: x", "B2/L-" + "16 violation: y", "L" + "1-H05 refusal: z",
                        "Verus CL-" + "06 refusal: w", "B" + "9 violation: v", "W" + "1 policy requires at least one band"):
            self.assertIsNotNone(AUDIT_CODE.search(literal), literal)
        with __import__("tempfile").TemporaryDirectory() as tmp:
            (Path(tmp) / "tool.py").write_text("# priced as before (RULE-282)\n")
            (Path(tmp) / "doc.md").write_text("see RULE-282 in the table\n")
            self.assertEqual([n for n, _ in audit_code_hits(tmp)], ["tool.py"])
        self.assertIsNone(AUDIT_CODE.search("Set fresh_rng to true and give an rng_stream_id."))

    def test_pack_docs_and_templates_carry_no_audit_code(self):
        """Every text file of the participant pack (documents, templates, examples, harness) matches no audit-code pattern; file names are checked too."""
        self.assertGreater(len([f for f in PACK.rglob("*") if f.is_file()]), 20, "the sweep read almost nothing, so it proves almost nothing")
        self.assertEqual(audit_code_hits(PACK), [])

    def test_the_sweep_itself_fails_on_an_internally_named_file(self):
        """Negative control for the sweep, not only the matcher: a planted file with an internal name, and one with an internal line, are both reported."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp)
            planted_name = "NOTE_wa" + "ve1.md"
            (pack / planted_name).write_text("clean text\n")
            (pack / "clean_name.md").write_text("see CL-" + "13 for details\n")
            (pack / "fine.md").write_text("nothing here\n")
            flagged = [name for name, _ in audit_code_hits(pack)]
        self.assertEqual(flagged, [planted_name, "clean_name.md"])

    def test_operations_has_the_queue_and_recovery_text_that_left_the_readme(self):
        text = read(ROOT / "docs/OPERATIONS.md")
        for needle in ("## Queues and recovery", "### Recover a failed publication", "gh run rerun PUBLISH_RUN_ID", "four active verification jobs"):
            self.assertIn(needle, text)

    def test_pool_text_from_rule_table(self):
        """Each starter/pack doc's pool sentence equals `budget_rule.message` in `evaluation/rust_v2/rules_v1.json`."""
        import json
        rules_doc = json.loads(read(ROOT / "evaluation/rust_v2/rules_v1.json"))
        by_id = {r["id"]: r for r in rules_doc["rules"]}
        self.assertIn("budget_rule", by_id)
        pool_sentence = by_id["budget_rule"]["message"]
        self.assertTrue(pool_sentence.startswith("Each run's error pool is delta / 2"))
        for rel in (
            "evaluation/starter/pack/AGENT_RULES.md",
            "evaluation/starter/pack/harness/LEAN_CHECKS.md",
            "evaluation/starter/pack/SUBMISSION_FORMAT.md",
        ):
            self.assertIn(pool_sentence, read(ROOT / rel), f"{rel} is missing budget_rule.message")


if __name__ == "__main__":
    unittest.main()
