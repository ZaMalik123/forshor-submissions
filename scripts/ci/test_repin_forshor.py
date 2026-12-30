"""The operational ForShor pin has one Python source (`evaluation/forshor_pin.py`, reading `evaluation/policy-trees.json`),
and `scripts/ci/repin_forshor.py` moves it together with the tables keyed by it.

Each repin runs in a copy of the repository tree against a throwaway ForShor git repository, so nothing here needs the network
or Lean. Run from the repository root: python -m pytest scripts/ci/test_repin_forshor.py -q."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts' / 'ci'))

import repin_forshor as rp  # noqa: E402

MODEL_PIN = '21e129aeefc0fd1bbb8fa63402f5799af2490788'
SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.pytest_cache', 'TableGeneration', 'dist-starter'}

#: What a child interpreter reports about every copy of the pin, read from a repository tree.
SNAPSHOT = r'''
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
sys.path[:0] = [str(root), str(root / 'scripts' / 'ci'), str(root / 'evaluation' / 'rust_v2')]
from evaluation.export_v2 import primitive_overlay, readout_overlay, windowed
import freeing_pre_free, policy_source, export_site_v2
trees = json.loads((root / 'evaluation' / 'policy-trees.json').read_text())['forshor']
print(json.dumps({
    'primitive_overlay': primitive_overlay.VERIFIER_PIN, 'readout_overlay': readout_overlay.VERIFIER_PIN,
    'windowed': windowed.FORSHOR, 'windowed_tree': windowed.TREE, 'freeing': freeing_pre_free.CURRENT_PIN,
    'rust_v2': export_site_v2.REFERENCE_READOUT['verifierPin'], 'model': export_site_v2.DEFAULT_MODEL['forshor']['pin'],
    'shave_pins': sorted(policy_source.SHAVE_PINS), 'optin': {k: sorted(v) for k, v in policy_source.OPTIN_LIFTED_AT_PIN.items()},
    'trees': trees,
}))
'''


def copy_tree(dest: Path) -> Path:
    """A copy of the working tree (tracked and untracked files, as `git ls-files -co` lists them)."""
    skip_prefixes = (('evaluation', 'rust_v2', 'pytests', 'data'), ('evaluation', 'export_v2', 'evidence-archive'))
    listing = subprocess.run(['git', 'ls-files', '-co', '--exclude-standard', '-z'], cwd=ROOT, capture_output=True, check=True).stdout
    for raw in listing.split(b'\0'):
        if not raw:
            continue
        rel = Path(raw.decode())
        if rel.parts[0] in SKIP_DIRS or any(rel.parts[:len(p)] == p for p in skip_prefixes) or not (ROOT / rel).is_file():
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
    return dest


def snapshot(root: Path) -> dict:
    done = subprocess.run([sys.executable, '-B', '-c', SNAPSHOT, str(root)], capture_output=True, text=True, cwd=root)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def shave_theorems(root: Path) -> list:
    text = (root / rp.POLICY_SOURCE).read_text(encoding='utf-8')
    old = json.loads((root / rp.POLICY_TREES).read_text())['forshor']['ref']
    a, b = rp._entry_block(text, old)
    return rp._shave_theorems(text[a:b])


def make_forshor(path: Path, theorems, skip=()) -> tuple:
    """A git repository declaring `theorem <last component>` for each name; returns (commit, tree)."""
    path.mkdir(parents=True)
    body = ''.join(f"theorem {name.rsplit('.', 1)[-1]} : True := trivial\n" for name in theorems if name not in skip)
    (path / 'Decls.lean').write_text('namespace Shor\n' + body + 'end Shor\n', encoding='utf-8')
    env = {**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.com',
           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.com'}
    for cmd in (['init', '-q'], ['add', '.'], ['commit', '-q', '-m', 'declarations']):
        subprocess.run(['git', '-C', str(path), *cmd], check=True, env=env, capture_output=True)
    rev = lambda spec: subprocess.run(['git', '-C', str(path), 'rev-parse', spec], check=True, capture_output=True, text=True).stdout.strip()
    return rev('HEAD'), rev('HEAD^{tree}')


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='repin-'))
        cls.base = copy_tree(cls.tmp / 'base')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fresh(self, name):
        """A private copy of the base tree: hard links are safe because the tool replaces files rather than writing through."""
        dest = self.tmp / name
        shutil.copytree(self.base, dest, copy_function=os.link)
        return dest


class OnePinSource(Fixture):
    def test_every_pin_keyed_table_names_operational_pin(self):
        snap = snapshot(self.base)
        pin = snap['trees']['ref']
        for name in ('primitive_overlay', 'readout_overlay', 'windowed', 'freeing', 'rust_v2'):
            with self.subTest(copy=name):
                self.assertEqual(snap[name], pin)
        self.assertIn(pin, snap['shave_pins'])
        self.assertIn(pin, snap['optin'])
        self.assertEqual(snap['windowed_tree'], snap['trees']['tree'])
        self.assertEqual(snap['model'], MODEL_PIN)
        self.assertNotEqual(pin, MODEL_PIN)

    def test_the_python_copies_follow_policy_trees(self):
        root = self.fresh('follow')
        fake = 'ab' * 20
        path = root / rp.POLICY_TREES
        trees = json.loads(path.read_text())
        trees['forshor']['ref'] = fake
        path.write_text(json.dumps(trees, indent=2) + '\n')
        snap = snapshot(root)
        for name in ('windowed', 'freeing', 'rust_v2'):
            with self.subTest(copy=name):
                self.assertEqual(snap[name], fake)
        # the two pricing overlays are hashed as rules (and frozen but for this literal): they stay literals, moved by the tool
        for name in ('primitive_overlay', 'readout_overlay'):
            self.assertNotEqual(snap[name], fake)
        self.assertEqual(snap['model'], MODEL_PIN)

    def test_the_tree_is_read_only_where_it_is_recorded(self):
        root = self.fresh('tree')
        code = ('import sys; sys.path.insert(0, sys.argv[1]); import forshor_pin as p; '
                'print(p.operational_pin()); p.operational_tree()')
        trees = json.loads((root / rp.POLICY_TREES).read_text())['forshor']
        done = subprocess.run([sys.executable, '-B', '-c', code, str(root / 'evaluation')], capture_output=True, text=True)
        self.assertIn('tree', trees)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), trees['ref'])


class Unlisted(unittest.TestCase):
    def test_unlisted_ref_lifts_nothing(self):
        import policy_source as ps
        b3 = ('import ForShor.ShorVerification.Framework.Policy\nnamespace PolicySubmission\n'
              'def submittedPrimitive : Shor.PrimitiveSynthesis := .adaptiveB3\n'
              'def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }\n'
              'def submittedFullRunDesign : Shor.FullRunDesign := { step2 := some (.catalytic 1 10000) }\n'
              'def points := #[1, 2, 3]\nend PolicySubmission\n')
        for ref in ('0' * 40, 'f' * 40):
            self.assertNotIn(ref, ps.OPTIN_LIFTED_AT_PIN)
            self.assertNotIn(ref, ps.SHAVE_PINS)
            self.assertEqual(ps.optin_lifted(ref), frozenset())
            with self.assertRaises(ValueError):
                ps.check_optin_pinned(ps.strip_lean_comments(b3), ref)


class Repin(Fixture):
    def test_repin_refuses_missing_theorem(self):
        root = self.fresh('refuse')
        names = shave_theorems(root)
        self.assertGreater(len(names), 10)
        missing = names[7]
        commit, tree = make_forshor(self.tmp / 'forshor_missing', names, skip={missing})
        before = {rel: (root / rel).read_bytes() for rel in (rp.POLICY_TREES, rp.POLICY_SOURCE, rp.READOUT, rp.PRIMITIVE, rp.WINDOWED, *rp.DOCS)}
        with self.assertRaises(rp.RepinError) as caught:
            rp.repin(root, commit, tree, self.tmp / 'forshor_missing', starter=False)
        self.assertIn(missing, str(caught.exception))
        self.assertEqual(before, {rel: (root / rel).read_bytes() for rel in before})
        done = subprocess.run([sys.executable, str(root / 'scripts/ci/repin_forshor.py'), '--ref', commit, '--tree', tree,
                               '--forshor', str(self.tmp / 'forshor_missing'), '--skip-starter'], capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn('refused', done.stderr)

    def test_repin_rejects_a_malformed_sha(self):
        root = self.fresh('malformed')
        with self.assertRaises(rp.RepinError):
            rp.repin(root, 'abc123', 'f' * 40, self.tmp, starter=False)

    def test_repin_round_trip(self):
        root = self.fresh('roundtrip')
        before_snap = snapshot(root)
        old = before_snap['trees']['ref']
        names = shave_theorems(root)
        commit, tree = make_forshor(self.tmp / 'forshor_ok', names)
        files = rp.repin(root, commit, tree, self.tmp / 'forshor_ok', starter=False)
        self.assertEqual(files, sorted([rp.POLICY_TREES, rp.POLICY_SOURCE, rp.READOUT, rp.PRIMITIVE, rp.WINDOWED, *rp.DOCS]))
        snap = snapshot(root)
        self.assertEqual(snap['trees']['ref'], commit)
        self.assertEqual(snap['trees']['tree'], tree)
        for name in ('primitive_overlay', 'readout_overlay', 'windowed', 'freeing', 'rust_v2'):
            with self.subTest(copy=name):
                self.assertEqual(snap[name], commit)
        self.assertEqual(snap['windowed_tree'], tree)
        self.assertEqual(snap['shave_pins'], sorted({*before_snap['shave_pins'], commit}))
        lift = sorted(json.loads(json.dumps(sorted(snapshot_lift(root)))))
        self.assertEqual(snap['optin'][commit], lift)
        self.assertEqual(snap['optin'][old], before_snap['optin'][old])
        self.assertEqual(len(lift), 7)
        self.assertNotIn('shavePrimitivePTP', lift)
        self.assertEqual(snap['model'], MODEL_PIN)
        for rel in rp.DOCS:
            text = (root / rel).read_text()
            self.assertIn(commit, text)
            self.assertNotIn(old, text)
        self.assertEqual((root / 'lake-manifest.json').read_bytes(), (self.base / 'lake-manifest.json').read_bytes())
        # the new SHAVE_PINS entry is the old one, theorem for theorem
        text = (root / rp.POLICY_SOURCE).read_text()
        a, b = rp._entry_block(text, commit)
        self.assertEqual(rp._shave_theorems(text[a:b]), names)
        # a second run with the same arguments changes nothing
        self.assertEqual(rp.repin(root, commit, tree, self.tmp / 'forshor_ok', starter=False), [])

    def test_a_failed_starter_build_restores_every_file(self):
        root = self.fresh('starter')
        names = shave_theorems(root)
        commit, tree = make_forshor(self.tmp / 'forshor_starter', names)
        watched = (rp.POLICY_TREES, rp.POLICY_SOURCE, rp.READOUT, rp.PRIMITIVE, rp.WINDOWED, *rp.DOCS)
        before = {rel: (root / rel).read_bytes() for rel in watched}
        with mock.patch.object(rp, 'build_starter', side_effect=rp.RepinError('starter exploded')):
            with self.assertRaises(rp.RepinError) as caught:
                rp.repin(root, commit, tree, self.tmp / 'forshor_starter')
        self.assertIn('starter exploded', str(caught.exception))
        self.assertIn('restored', str(caught.exception))
        self.assertEqual(before, {rel: (root / rel).read_bytes() for rel in watched})
        self.assertEqual(snapshot(root)['trees']['ref'], snapshot(self.base)['trees']['ref'])
        self.assertEqual([p.name for p in root.rglob('*') if p.is_file() and re.search(r'\.(json|py|md)\.[A-Za-z0-9_]{8}$', p.name)], [])

    def test_a_failed_starter_build_exits_non_zero_from_the_command_line(self):
        root = self.fresh('starter_cli')
        names = shave_theorems(root)
        commit, tree = make_forshor(self.tmp / 'forshor_starter_cli', names)
        build = root / 'evaluation/starter/build_starter_pack.py'
        build.write_text('import sys\nsys.exit(3)\n')
        done = subprocess.run([sys.executable, str(root / 'scripts/ci/repin_forshor.py'), '--ref', commit, '--tree', tree,
                               '--forshor', str(self.tmp / 'forshor_starter_cli')], capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn('restored', done.stderr)
        self.assertEqual(snapshot(root)['trees']['ref'], snapshot(self.base)['trees']['ref'])

    def test_a_failed_replacement_restores_every_file(self):
        root = self.fresh('restore')
        before = {rel: (root / rel).read_bytes() for rel in (rp.POLICY_TREES, rp.READOUT)}
        real = os.replace
        calls = []

        def second_fails(src, dst):
            calls.append(dst)
            if len(calls) == 2:
                raise OSError('disk full')
            return real(src, dst)
        targets = {rel: f'changed {rel}\n' for rel in (rp.POLICY_TREES, rp.READOUT)}
        with mock.patch.object(rp.os, 'replace', side_effect=second_fails):
            with self.assertRaises(OSError):
                rp.write_all(root, targets)
        self.assertGreaterEqual(len(calls), 2)
        self.assertEqual(before, {rel: (root / rel).read_bytes() for rel in before})
        self.assertEqual(sorted(p.name for p in (root / 'evaluation').glob('policy-trees.json.*')), [])


def snapshot_lift(root: Path):
    code = ('import sys; sys.path.insert(0, sys.argv[1] + "/scripts/ci"); import policy_source as p; '
            'print(__import__("json").dumps(sorted(p.OPTIN_B3_RANKABLE_LIFT)))')
    done = subprocess.run([sys.executable, '-B', '-c', code, str(root)], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


if __name__ == '__main__':
    unittest.main()
