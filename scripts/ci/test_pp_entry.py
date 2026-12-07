"""pp_entry: the CI step that copies the PhaseProduct-board entry an order-finding submission names. No network: the
GitHub API is a dictionary of URLs."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]

import pp_entry  # noqa: E402

ID = "ab" * 20
COMMIT = "c" * 40
API = f"https://api.github.com/repos/{pp_entry.REPOSITORY}"
SOURCE = f'namespace PolicySubmission\ndef phaseProductEntry : String := "{ID}"\ndef policy := 1\nend PolicySubmission\n'


def archive(entries, files, ref=COMMIT):
    """The API pages of an archive whose branch tip is COMMIT; the files are served at `ref`."""
    pages = {f"{API}/commits/{pp_entry.BRANCH}": {"sha": COMMIT},
             f"{API}/contents/{pp_entry.INDEX_PATH}?ref={ref}": {"schema": "forshor.policy-archive/v1", "policies": entries}}
    for (head, name), doc in files.items():
        pages[f"{API}/contents/{pp_entry.ENTRY_DIR}/{head}/{name}.json?ref={ref}"] = doc
    asked = []

    def fetch(url, raw):
        asked.append((url, raw))
        if url not in pages:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return json.dumps(pages[url]).encode()
    return fetch, asked


class PPEntry(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.out = Path(self.t.name) / "pp-entry"

    def tearDown(self):
        self.t.cleanup()

    def test_the_named_entry_is_copied_in_the_layout_the_verifier_reads(self):
        entry = {"policy_id": ID, "digest": "d" * 16, "mode": "pair", "board": "pp"}
        fetch, asked = archive([entry], {(ID, "verification"): {"envelope": {"x": 1}}, (ID, "policy"): {"digest": "d" * 16}})
        lookup = pp_entry.fetch_entry(SOURCE, self.out, fetch)
        self.assertEqual(lookup, {"schema": pp_entry.LOOKUP_SCHEMA, "id": ID, "found": True, "archiveCommit": COMMIT})
        self.assertEqual(json.loads((self.out / "entry.json").read_text()), entry)
        self.assertEqual(json.loads((self.out / "verification.json").read_text()), {"envelope": {"x": 1}})
        self.assertEqual(json.loads((self.out / "lookup.json").read_text()), lookup)
        self.assertTrue(all(raw for url, raw in asked if "/contents/" in url), "file contents are asked for raw")
        sys.path.insert(0, str(HERE.parents[1] / "evaluation"))
        from export_v2 import pp_input
        self.assertEqual(pp_entry.LOOKUP_SCHEMA, pp_input.LOOKUP_SCHEMA, "the writer and the reader name one schema")
        self.assertEqual(pp_input.load(self.out, ID)["entry"], entry)

    def test_every_file_is_read_at_the_commit_read_first_not_at_the_branch(self):
        # Fails if the index and the entry's files are read at the branch name: an archive push between two reads would
        # give a bundle whose files come from two commits, under a lookup that names only one.
        entry = {"policy_id": ID, "digest": "d" * 16, "mode": "pair", "board": "pp"}
        files = {(ID, "verification"): {"envelope": {"x": 1}}, (ID, "policy"): {"digest": "d" * 16}}
        fetch, asked = archive([entry], files)
        self.assertTrue(pp_entry.fetch_entry(SOURCE, self.out, fetch)["found"])
        self.assertTrue(all(url.endswith(f"?ref={COMMIT}") for url, _ in asked if "/contents/" in url), asked)
        self.assertEqual([url for url, _ in asked][0], f"{API}/commits/{pp_entry.BRANCH}", "the commit is read first")
        fetch, _ = archive([entry], files, ref=pp_entry.BRANCH)
        self.assertIsNone(pp_entry.fetch_entry(SOURCE, Path(self.t.name) / "at-branch", fetch))

    def test_an_id_the_archive_does_not_have_is_recorded_as_not_found(self):
        fetch, _ = archive([{"policy_id": "9" * 40}], {})
        self.assertFalse(pp_entry.fetch_entry(SOURCE, self.out, fetch)["found"])
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["lookup.json"])

    def test_nothing_is_written_when_the_file_names_no_entry_or_the_archive_cannot_be_read(self):
        fetch, asked = archive([], {})
        self.assertIsNone(pp_entry.fetch_entry("namespace PolicySubmission\ndef policy := 1\nend PolicySubmission\n", self.out, fetch))
        self.assertEqual(asked, [], "a file that names no entry costs no request")
        self.assertIsNone(pp_entry.fetch_entry(SOURCE.replace(ID, ID.upper()), self.out, fetch), "a refused declaration")
        broken = {"policy_id": ID, "board": "pp"}
        fetch, _ = archive([broken], {})                    # the entry's files are missing: an incomplete bundle is no bundle
        self.assertIsNone(pp_entry.fetch_entry(SOURCE, self.out, fetch))
        self.assertFalse(self.out.exists())

    def test_the_cli_never_fails_the_job(self):
        self.assertEqual(pp_entry.main(["fetch", "--source", str(Path(self.t.name) / "missing.lean"), "--out", str(self.out)]), 0)


if __name__ == "__main__":
    unittest.main()
