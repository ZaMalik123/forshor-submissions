from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

from verification_identity import identity, valid_receipt, reuse, write_identity


class VerificationIdentityTests(unittest.TestCase):
    def test_commit_and_configuration_change_identity(self):
        with patch('subprocess.check_output', return_value=b'contract-v1'):
            first = identity(Path('.'), 'a' * 40)
            self.assertNotEqual(first['key'], identity(Path('.'), 'b' * 40)['key'])
        with patch('subprocess.check_output', return_value=b'contract-v2'):
            self.assertNotEqual(first['key'], identity(Path('.'), 'a' * 40)['key'])

    def test_forged_or_incomplete_receipts_are_not_reusable(self):
        expected = identity(Path('.'), 'a' * 40)
        receipt = {**expected, 'runId': '123', 'runAttempt': 2, 'pullRequest': 1}
        self.assertTrue(valid_receipt(receipt, expected))
        self.assertFalse(valid_receipt({**receipt, 'fingerprint': 'forged'}, expected))
        self.assertFalse(valid_receipt({**receipt, 'runId': '../elsewhere'}, expected))
        self.assertFalse(valid_receipt({**receipt, 'runAttempt': 0}, expected))

    def test_inputs_flag_prints_exactly_the_fingerprinted_paths(self):
        # I-15: the restart workflow compares these paths between a run's base and main; one list, not a copy.
        import sys
        from verification_identity import INPUTS
        script = Path(__file__).with_name('verification_identity.py')
        done = subprocess.run([sys.executable, '-I', str(script), '--inputs'], capture_output=True, text=True)
        self.assertEqual((done.returncode, json.loads(done.stdout)), (0, INPUTS))
        self.assertNotEqual(subprocess.run([sys.executable, '-I', str(script)], capture_output=True, text=True).returncode, 0, '--head is still required otherwise')

    def test_ci_only_edits_do_not_invalidate_math_but_scoring_changes_do(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(['git', 'init', '-q', directory], check=True)
            (root / 'TableGeneration').mkdir()
            (root / 'TableGeneration/Basic.lean').write_text('contract')
            subprocess.run(['git', '-C', directory, 'add', '.'], check=True)
            subprocess.run(['git', '-C', directory, '-c', 'user.name=test', '-c', 'user.email=test@example.com',
                            'commit', '-qm', 'contract'], check=True)
            first = identity(root, 'a' * 40)
            (root / 'README.md').write_text('docs')
            subprocess.run(['git', '-C', directory, 'add', '.'], check=True)
            subprocess.run(['git', '-C', directory, '-c', 'user.name=test', '-c', 'user.email=test@example.com',
                            'commit', '-qm', 'docs'], check=True)
            self.assertEqual(first, identity(root, 'a' * 40))
            (root / 'TableGeneration/Basic.lean').write_text('new contract')
            subprocess.run(['git', '-C', directory, 'add', '.'], check=True)
            subprocess.run(['git', '-C', directory, '-c', 'user.name=test', '-c', 'user.email=test@example.com',
                            'commit', '-qm', 'contract change'], check=True)
            self.assertNotEqual(first['key'], identity(root, 'a' * 40)['key'])

    def test_committed_policy_options_guard_controls_receipt_reuse(self):
        with tempfile.TemporaryDirectory(prefix="receipt-identity-") as d:
            root = Path(d)

            def git(*args):
                subprocess.run([
                    "git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Local Test",
                    "-c", "user.email=local-test@example.invalid", *args], cwd=root, check=True,
                    stdout=subprocess.DEVNULL)

            git("init", "-q")
            helper = root / "evaluation/starter/pack/harness/policy_options.py"
            helper.parent.mkdir(parents=True)
            helper.write_text("# initial guard\n")
            git("add", "--", "evaluation")
            git("commit", "-q", "--no-gpg-sign", "-m", "Initial guard")
            before = identity(root, "a" * 40)
            helper.write_text("# updated guard\n")
            self.assertEqual(identity(root, "a" * 40), before)
            git("add", "--", str(helper.relative_to(root)))
            git("commit", "-q", "--no-gpg-sign", "-m", "Update only the imported guard")
            self.assertNotEqual(identity(root, "a" * 40)["fingerprint"], before["fingerprint"])

    def test_the_pinned_synthesis_table_controls_receipt_reuse(self):
        # Production change that would fail this: dropping the pinned direct-synthesis table or its pin from the
        # verification identity. A new table moves every direct price, so it must re-verify already-verified heads.
        from verification_identity import INPUTS
        self.assertIn("evaluation/export_v2/data/synthesis", INPUTS)
        with tempfile.TemporaryDirectory(prefix="receipt-identity-") as d:
            root = Path(d)

            def git(*args):
                subprocess.run([
                    "git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Local Test",
                    "-c", "user.email=local-test@example.invalid", *args], cwd=root, check=True,
                    stdout=subprocess.DEVNULL)

            git("init", "-q")
            pin = root / "evaluation/export_v2/data/synthesis/pin.json"
            pin.parent.mkdir(parents=True)
            pin.write_text('{"provisional": true}\n')
            git("add", "--", "evaluation")
            git("commit", "-q", "--no-gpg-sign", "-m", "Initial pin")
            before = identity(root, "a" * 40)
            pin.write_text('{"provisional": false}\n')
            git("add", "--", "evaluation")
            git("commit", "-q", "--no-gpg-sign", "-m", "Final pin")
            self.assertNotEqual(identity(root, "a" * 40)["fingerprint"], before["fingerprint"])

    def test_committed_policy_source_gate_controls_receipt_reuse(self):
        # Production change that would fail this: dropping scripts/ci/policy_source.py from INPUTS. Since W8 that module decides, through
        # without_default_selectors, whether intake refuses or accepts a selector token, so a change to it must re-verify already-verified heads.
        with tempfile.TemporaryDirectory(prefix="receipt-identity-") as d:
            root = Path(d)

            def git(*args):
                subprocess.run([
                    "git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Local Test",
                    "-c", "user.email=local-test@example.invalid", *args], cwd=root, check=True,
                    stdout=subprocess.DEVNULL)

            git("init", "-q")
            gate = root / "scripts/ci/policy_source.py"
            gate.parent.mkdir(parents=True)
            gate.write_text("# initial source gate\n")
            git("add", "--", "scripts")
            git("commit", "-q", "--no-gpg-sign", "-m", "Initial source gate")
            before = identity(root, "a" * 40)
            gate.write_text("# updated source gate\n")
            self.assertEqual(identity(root, "a" * 40), before)      # uncommitted edits never move the fingerprint
            git("add", "--", str(gate.relative_to(root)))
            git("commit", "-q", "--no-gpg-sign", "-m", "Update only the source gate")
            self.assertNotEqual(identity(root, "a" * 40)["fingerprint"], before["fingerprint"])

    def test_exact_accepted_receipt_skips_verification(self):
        expected = identity(Path('.'), 'a' * 40)
        receipt = {**expected, 'runId': '123', 'runAttempt': 1, 'pullRequest': 1}
        index = {'policies': [{'policy_id': 'a' * 40, 'source': {'run_id': '123'}}]}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'GH_TOKEN': 'test-only'}), \
                patch('urllib.request.urlopen', side_effect=[io.StringIO(json.dumps(receipt)), io.StringIO(json.dumps(index))]):
            self.assertTrue(reuse(Path('.'), 'a' * 40, Path(directory)))
            self.assertEqual(json.loads((Path(directory) / 'reused-verification.json').read_text()), receipt)

    def test_receipt_for_a_replaced_configuration_is_not_reused(self):
        expected = identity(Path('.'), 'a' * 40)
        receipt = {**expected, 'runId': '123', 'runAttempt': 1, 'pullRequest': 1}
        index = {'policies': [{'policy_id': 'a' * 40, 'source': {'run_id': '456'}}]}
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'GH_TOKEN': 'test-only'}), \
                patch('urllib.request.urlopen', side_effect=[io.StringIO(json.dumps(receipt)), io.StringIO(json.dumps(index))]):
            self.assertFalse(reuse(Path('.'), 'a' * 40, Path(directory)))

    def test_missing_receipt_is_a_miss_but_api_failure_is_not(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'GH_TOKEN': 'test-only'}):
            with patch('urllib.request.urlopen', side_effect=urllib.error.HTTPError('https://api.github.com', 404, '', {}, None)):
                self.assertFalse(reuse(Path('.'), 'a' * 40, Path(directory)))
            with patch('urllib.request.urlopen', side_effect=urllib.error.HTTPError('https://api.github.com', 403, '', {}, None)):
                with self.assertRaises(urllib.error.HTTPError):
                    reuse(Path('.'), 'a' * 40, Path(directory))

    def committed_inputs(self, directory):
        subprocess.run(['git', 'init', '-q', directory], check=True)
        (Path(directory) / 'TableGeneration').mkdir()
        (Path(directory) / 'TableGeneration/Basic.lean').write_text('contract')
        subprocess.run(['git', '-C', directory, 'add', '.'], check=True)
        subprocess.run(['git', '-C', directory, '-c', 'user.name=test', '-c', 'user.email=test@example.com', 'commit', '-qm', 'contract'], check=True)
        return Path(directory)

    def test_write_identity_writes_only_the_marker_and_makes_no_request(self):
        # I-21: the verify job needs the marker the publisher compares (publication.js `archive`), not the receipt lookup that never hits.
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as out, patch('urllib.request.urlopen', side_effect=AssertionError('no request')):
            root = self.committed_inputs(d)
            expected = write_identity(root, 'a' * 40, Path(out) / 'artifacts')
            self.assertEqual(sorted(p.name for p in (Path(out) / 'artifacts').iterdir()), ['verification-identity.json'])
            self.assertEqual(json.loads((Path(out) / 'artifacts/verification-identity.json').read_text()), expected)
            self.assertEqual(expected, identity(root, 'a' * 40))

    def test_the_marker_is_byte_identical_to_the_one_reuse_writes(self):
        # Staleness checks compare this file's keys with main's identity; the new mode must not change a byte of it.
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as old, tempfile.TemporaryDirectory() as new, \
                patch.dict(os.environ, {'GH_TOKEN': 'test-only'}), \
                patch('urllib.request.urlopen', side_effect=urllib.error.HTTPError('https://api.github.com', 404, '', {}, None)):
            root = self.committed_inputs(d)
            self.assertFalse(reuse(root, 'a' * 40, Path(old)))
            write_identity(root, 'a' * 40, Path(new))
            self.assertEqual((Path(old) / 'verification-identity.json').read_bytes(), (Path(new) / 'verification-identity.json').read_bytes())

    def test_the_command_line_flag_needs_no_token_and_prints_nothing_for_the_output_file(self):
        script = Path(__file__).with_name('verification_identity.py')
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as out:
            root = self.committed_inputs(d)
            env = {k: v for k, v in os.environ.items() if k != 'GH_TOKEN'}
            done = subprocess.run([sys.executable, '-I', str(script), '--head', 'a' * 40, '--root', str(root), '--write-identity', out], env=env, capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout), (0, ''), done.stderr)
            self.assertEqual(json.loads((Path(out) / 'verification-identity.json').read_text()), identity(root, 'a' * 40))
            old = subprocess.run([sys.executable, '-I', str(script), '--head', 'a' * 40, '--root', str(root), '--reuse', out], env=env, capture_output=True, text=True)
            self.assertNotEqual(old.returncode, 0, 'the old interface still needs its token: it is kept only for pull requests opened before the flag existed')


if __name__ == '__main__':
    unittest.main()
import io
import json
import os
import sys
