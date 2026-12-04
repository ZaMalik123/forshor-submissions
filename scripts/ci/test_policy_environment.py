import copy
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from policy_environment import (await_toolchain, build, configuration, drop_incompatible_restore, run_with_disk_budget, run_with_retry,
                                share_matching_dependencies)

ROOT = Path(__file__).resolve().parents[2]


class PolicyEnvironmentTests(unittest.TestCase):
    def test_only_the_trusted_public_pin_and_self_sto_are_allowed(self):
        config = json.loads((ROOT / 'evaluation/policy-trees.json').read_text())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'evaluation').mkdir()
            for key, value in [('forshor', {**config['forshor'], 'repo': 'https://untrusted.example/tree'}), ('sto', {'repo': 'elsewhere'})]:
                bad = copy.deepcopy(config); bad[key] = value
                (root / 'evaluation/policy-trees.json').write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    configuration(root)

    def test_wrong_forshor_checkout_is_rejected_before_building(self):
        with patch('subprocess.check_output', return_value='a' * 40), patch('subprocess.run') as run:
            with self.assertRaisesRegex(ValueError, 'pin'):
                build(ROOT, Path('/tmp/wrong-forshor'), Path('/tmp/unused-policy-log.json'))
            run.assert_not_called()

    def test_disk_guard_stops_its_own_process_group_before_logs_are_lost(self):
        process = Mock(pid=123, returncode=None)
        process.poll.return_value = None
        with patch('policy_environment.subprocess.Popen', return_value=process), \
             patch('policy_environment.shutil.disk_usage', return_value=SimpleNamespace(free=2 << 30)), \
             patch('policy_environment.os.killpg') as kill:
            with self.assertRaisesRegex(RuntimeError, '3 GiB'):
                run_with_disk_budget(['lake', 'build'], ROOT, {})
        kill.assert_called_once_with(123, signal.SIGTERM)
        process.wait.assert_called_once_with(timeout=10)

    def test_failed_build_exit_is_preserved(self):
        process = Mock(returncode=7)
        process.poll.return_value = 7
        with patch('policy_environment.subprocess.Popen', return_value=process):
            with self.assertRaises(subprocess.CalledProcessError) as failure:
                run_with_disk_budget(['lake', 'build'], ROOT, {})
        self.assertEqual(failure.exception.returncode, 7)

    def test_mathlib_fetch_uses_a_cache_supported_root(self):
        config = configuration(ROOT)
        with tempfile.TemporaryDirectory() as directory, \
             patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch('policy_environment.share_matching_dependencies'), \
             patch('policy_environment.verify_mathlib_cache'), \
             patch('policy_environment.run_with_disk_budget') as run:
            log = Path(directory) / 'bootstrap.json'
            build(ROOT, Path(directory), log)
            calls = run.call_args_list
            self.assertEqual(calls[0].args[0], ['lake', 'exe', 'cache', 'get', 'Mathlib'])
            self.assertEqual(calls[2].args[0], ['lake', 'exe', 'cache', 'get', 'Mathlib'])
            self.assertTrue(all(c.args[2]['MATHLIB_NO_CACHE_ON_UPDATE'] == '1' for c in calls))
            self.assertEqual(len(json.loads(log.read_text())), 4)

    def test_larger_bootstrap_can_use_more_threads(self):
        config = configuration(ROOT)
        with tempfile.TemporaryDirectory() as directory, \
             patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch('policy_environment.share_matching_dependencies'), \
             patch('policy_environment.verify_mathlib_cache'), \
             patch.dict('os.environ', {'POLICY_BOOTSTRAP_THREADS': '4'}), \
             patch('policy_environment.run_with_disk_budget') as run:
            build(ROOT, Path(directory), Path(directory) / 'bootstrap.json')
            self.assertTrue(all(c.args[2]['LEAN_NUM_THREADS'] == '4' for c in run.call_args_list))

    def test_missing_compiled_cache_cannot_fall_back_to_a_long_source_build(self):
        config = configuration(ROOT)
        with tempfile.TemporaryDirectory() as directory, \
             patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch('policy_environment.run_with_disk_budget') as run:
            with self.assertRaisesRegex(RuntimeError, 'refusing to rebuild Mathlib'):
                build(ROOT, Path(directory), Path(directory) / 'bootstrap.json')
            self.assertEqual(len(run.call_args_list), 1)
            self.assertEqual(run.call_args.args[0], ['lake', 'exe', 'cache', 'get', 'Mathlib'])

    def test_unbounded_bootstrap_parallelism_is_rejected(self):
        config = configuration(ROOT)
        with patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch.dict('os.environ', {'POLICY_BOOTSTRAP_THREADS': '64'}):
            with self.assertRaisesRegex(ValueError, 'threads'):
                build(ROOT, Path('/tmp'), Path('/tmp/unused-policy-log.json'))

    def test_failed_stage_still_writes_timing_and_disk_diagnostics(self):
        config = configuration(ROOT)
        with tempfile.TemporaryDirectory() as directory, \
             patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch('policy_environment.run_with_disk_budget', side_effect=RuntimeError('disk budget')):
            log = Path(directory) / 'bootstrap.json'
            with self.assertRaisesRegex(RuntimeError, 'disk budget'):
                build(ROOT, Path(directory), log)
            stages = json.loads(log.read_text())
            self.assertEqual(len(stages), 1)
            self.assertFalse(stages[0]['success'])
            self.assertIn('diskFreeGiB', stages[0])

    def test_dependencies_are_shared_only_for_identical_trusted_pins(self):
        with tempfile.TemporaryDirectory() as directory:
            source, destination = Path(directory) / 'forshor', Path(directory) / 'sto'
            common = {'name': 'mathlib', 'type': 'git', 'url': 'https://example/mathlib', 'rev': 'a' * 40}
            different = {**common, 'name': 'different'}
            for root, packages in [(source, [common, different]), (destination, [common, {**different, 'rev': 'b' * 40}])]:
                root.mkdir()
                (root / 'lake-manifest.json').write_text(json.dumps({'packages': packages}))
                for package in packages:
                    (root / '.lake/packages' / package['name']).mkdir(parents=True)
            share_matching_dependencies(destination, source)
            shared = destination / '.lake/packages/mathlib'
            self.assertTrue(shared.is_symlink())
            self.assertFalse(shared.readlink().is_absolute())
            self.assertEqual(shared.resolve(), (source / '.lake/packages/mathlib').resolve())
            self.assertFalse((destination / '.lake/packages/different').is_symlink())
            # Restored relative links remain safe to prepare again.
            share_matching_dependencies(destination, source)
            self.assertTrue(shared.is_dir())


def _build_with(env, directory, **kwargs):
    """`build` with every external effect patched out; returns the `lake` commands run, the timing records, and the share mock."""
    config = configuration(ROOT)
    with patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
         patch('policy_environment.share_matching_dependencies') as share, \
         patch('policy_environment.verify_mathlib_cache'), \
         patch('policy_environment.time.sleep'), \
         patch.dict('os.environ', env), \
         patch('policy_environment.run_with_disk_budget') as run:
        log = Path(directory) / 'bootstrap.json'
        build(ROOT, Path(directory), log, **kwargs)
        return [c.args[0] for c in run.call_args_list], json.loads(log.read_text()), share


class CacheGetSkipTests(unittest.TestCase):
    """The Mathlib fetch is skipped only for an exact cache hit that still holds the compiled Mathlib."""

    def test_cache_get_skipped_only_on_exact_hit_with_sentinel(self):
        get = ['lake', 'exe', 'cache', 'get', 'Mathlib']
        with tempfile.TemporaryDirectory() as directory:
            commands, records, _ = _build_with({'POLICY_FORSHOR_CACHE_HIT': 'true', 'POLICY_STO_CACHE_HIT': 'true'}, directory)
        self.assertEqual(commands.count(get), 0)
        self.assertEqual([c[:2] for c in commands], [['lake', 'build'], ['lake', 'build']])
        self.assertEqual([r.get('skipped') for r in records], ['exact cache hit', None, 'exact cache hit', None])
        self.assertTrue(all(r['success'] for r in records))

    def test_only_the_tree_that_hit_is_skipped(self):
        get = ['lake', 'exe', 'cache', 'get', 'Mathlib']
        with tempfile.TemporaryDirectory() as directory:
            commands, records, _ = _build_with({'POLICY_FORSHOR_CACHE_HIT': 'true', 'POLICY_STO_CACHE_HIT': 'false'}, directory)
        self.assertEqual(commands.count(get), 1)
        self.assertEqual([r['cacheHit'] for r in records], [True, True, False, False])

    def test_fallback_restore_or_miss_always_fetches(self):
        get = ['lake', 'exe', 'cache', 'get', 'Mathlib']
        for env in ({}, {'POLICY_FORSHOR_CACHE_HIT': 'false', 'POLICY_FORSHOR_MATCHED_KEY': 'policy-forshor-v2-Linux-X64-old'}, {'POLICY_FORSHOR_CACHE_HIT': ''}):
            with tempfile.TemporaryDirectory() as directory:
                commands, records, _ = _build_with({'POLICY_STO_CACHE_HIT': '', **env}, directory)
            self.assertEqual(commands.count(get), 2, env)
        self.assertEqual(records[0]['matchedKey'], None)

    def test_exact_hit_without_the_compiled_mathlib_still_fetches_then_refuses(self):
        config = configuration(ROOT)
        with tempfile.TemporaryDirectory() as directory, \
             patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch.dict('os.environ', {'POLICY_FORSHOR_CACHE_HIT': 'true'}), \
             patch('policy_environment.run_with_disk_budget') as run:
            with self.assertRaisesRegex(RuntimeError, 'refusing to rebuild Mathlib'):
                build(ROOT, Path(directory), Path(directory) / 'bootstrap.json')
            self.assertEqual([c.args[0] for c in run.call_args_list], [['lake', 'exe', 'cache', 'get', 'Mathlib']])

    def test_matched_key_is_recorded_for_the_first_real_measurement(self):
        with tempfile.TemporaryDirectory() as directory:
            _, records, _ = _build_with({'POLICY_FORSHOR_MATCHED_KEY': 'policy-forshor-v2-Linux-X64-abc', 'POLICY_STO_MATCHED_KEY': ''}, directory)
        self.assertEqual({r['matchedKey'] for r in records if r['tree'] == 'ForShor'}, {'policy-forshor-v2-Linux-X64-abc'})
        self.assertEqual({r['matchedKey'] for r in records if r['tree'] == 'STO'}, {None})

    def test_skip_sto_builds_only_forshor_and_never_shares_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            commands, records, share = _build_with({}, directory, build_sto=False)
        share.assert_not_called()
        self.assertEqual([(r['tree'], r['stage']) for r in records], [('ForShor', 'dependencies'), ('ForShor', 'build')])
        self.assertEqual(len(commands), 2)
        with tempfile.TemporaryDirectory() as directory:
            commands, records, share = _build_with({}, directory)
        share.assert_called_once()
        self.assertEqual(len(records), 4)


class RetryTests(unittest.TestCase):
    def test_cache_get_retries_network_failures_not_disk_failures(self):
        failure = subprocess.CalledProcessError(1, ['lake'])
        with patch('policy_environment.time.sleep') as sleep, \
             patch('policy_environment.run_with_disk_budget', side_effect=[failure, failure, None]) as run:
            run_with_retry(['lake'], ROOT, {})
            self.assertEqual(run.call_count, 3)
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [5, 20])
        with patch('policy_environment.time.sleep'), \
             patch('policy_environment.run_with_disk_budget', side_effect=RuntimeError('disk budget')) as run:
            with self.assertRaisesRegex(RuntimeError, 'disk budget'):
                run_with_retry(['lake'], ROOT, {})
            self.assertEqual(run.call_count, 1)
        with patch('policy_environment.time.sleep'), \
             patch('policy_environment.run_with_disk_budget', side_effect=[failure, failure, failure]) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                run_with_retry(['lake'], ROOT, {})
            self.assertEqual(run.call_count, 3)

    def test_only_the_fetch_is_retried_never_a_build(self):
        config = configuration(ROOT)
        failure = subprocess.CalledProcessError(1, ['lake'])
        with tempfile.TemporaryDirectory() as directory, \
             patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch('policy_environment.share_matching_dependencies'), patch('policy_environment.verify_mathlib_cache'), \
             patch('policy_environment.time.sleep'), \
             patch('policy_environment.run_with_disk_budget', side_effect=[None, failure]) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                build(ROOT, Path(directory), Path(directory) / 'bootstrap.json')
            self.assertEqual(run.call_count, 2)


class ToolchainMarkerTests(unittest.TestCase):
    def test_toolchain_prefetch_marker_protocol(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory)
            # Nothing started (no pid file): the old behaviour, no waiting, no install.
            with patch('policy_environment.subprocess.run') as run:
                self.assertEqual(await_toolchain([ROOT], marker), 'off')
                self.assertEqual(await_toolchain([ROOT], None), 'off')
                run.assert_not_called()
            (marker / 'pid').write_text(str(os.getpid()))
            (marker / 'done').write_text('')
            with patch('policy_environment.subprocess.run') as run:
                self.assertEqual(await_toolchain([ROOT], marker), 'done')
                run.assert_not_called()
            (marker / 'done').unlink()
            (marker / 'failed').write_text('')
            with patch('policy_environment.subprocess.run') as run:
                self.assertEqual(await_toolchain([ROOT, Path('/x')], marker), 'foreground')
            command = run.call_args.args[0]
            self.assertEqual(command[0], 'bash')
            self.assertTrue(command[1].endswith('prefetch_toolchain.sh'))
            self.assertEqual(command[2:], [str(ROOT), '/x'])
            self.assertEqual(run.call_args.kwargs['env']['POLICY_TOOLCHAIN_DIR'], str(marker))

    def test_a_vanished_background_process_falls_back_at_once(self):
        with tempfile.TemporaryDirectory() as directory, patch('policy_environment.subprocess.run') as run, \
             patch('policy_environment.time.sleep', side_effect=AssertionError('waited for a process that is gone')):
            marker = Path(directory)
            gone = subprocess.Popen(['true']); gone.wait()
            (marker / 'pid').write_text(str(gone.pid))
            self.assertEqual(await_toolchain([ROOT], marker, wait=600), 'foreground')
            run.assert_called_once()

    def test_a_slow_background_process_is_stopped_and_replaced_after_the_wait(self):
        with tempfile.TemporaryDirectory() as directory, patch('policy_environment.subprocess.run') as run, \
             patch('policy_environment.time.sleep'), patch('policy_environment.os.killpg') as kill:
            marker = Path(directory)
            (marker / 'pid').write_text(str(os.getpid()))
            self.assertEqual(await_toolchain([ROOT], marker, wait=0), 'foreground')
            kill.assert_called_once_with(os.getpid(), signal.SIGTERM)
            run.assert_called_once()

    def test_build_waits_for_the_toolchain_before_any_lake_call(self):
        order = []
        config = configuration(ROOT)
        with tempfile.TemporaryDirectory() as directory, \
             patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch('policy_environment.share_matching_dependencies'), patch('policy_environment.verify_mathlib_cache'), \
             patch('policy_environment.await_toolchain', side_effect=lambda *a, **k: order.append('toolchain')), \
             patch('policy_environment.run_with_disk_budget', side_effect=lambda *a, **k: order.append('lake')):
            build(ROOT, Path(directory), Path(directory) / 'bootstrap.json')
        self.assertEqual(order[0], 'toolchain')
        self.assertEqual(order.count('toolchain'), 1)


def _git(directory, *args):
    return subprocess.run(['git', '-C', str(directory), '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                          check=True, capture_output=True, text=True).stdout.strip()


class FallbackRestoreTests(unittest.TestCase):
    def _tree(self, directory, pinned_rev_of):
        """A tree whose `.lake/packages/mathlib` is a real git repository, and whose manifest pins `pinned_rev_of(head_commit)`."""
        root = Path(directory)
        package = root / '.lake/packages/mathlib'
        package.mkdir(parents=True)
        _git(package, 'init', '-q')
        (package / 'f').write_text('x')
        _git(package, 'add', '.')
        _git(package, 'commit', '-qm', 'x')
        head = _git(package, 'rev-parse', 'HEAD')
        (root / 'lake-manifest.json').write_text(json.dumps({'packages': [
            {'name': 'mathlib', 'type': 'git', 'rev': pinned_rev_of(head)}, {'name': 'local', 'type': 'path', 'dir': '../x'}]}))
        return root

    def test_fallback_restore_with_changed_dependency_rev_is_discarded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self._tree(directory, lambda head: 'b' * 40)
            self.assertTrue(drop_incompatible_restore(root, exact_hit=False))
            self.assertFalse((root / '.lake').exists())
            self.assertTrue((root / 'lake-manifest.json').exists())

    def test_fallback_restore_with_the_same_dependency_rev_is_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self._tree(directory, lambda head: head)
            self.assertFalse(drop_incompatible_restore(root, exact_hit=False))
            self.assertTrue((root / '.lake/packages/mathlib').is_dir())

    def test_an_exact_hit_is_not_checked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self._tree(directory, lambda head: 'b' * 40)
            self.assertFalse(drop_incompatible_restore(root, exact_hit=True))
            self.assertTrue((root / '.lake').exists())

    def test_a_dangling_package_link_or_a_non_repository_is_discarded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.lake/packages').mkdir(parents=True)
            (root / '.lake/packages/mathlib').symlink_to('../../../gone')
            (root / 'lake-manifest.json').write_text(json.dumps({'packages': [{'name': 'mathlib', 'type': 'git', 'rev': 'a' * 40}]}))
            self.assertTrue(drop_incompatible_restore(root, exact_hit=False))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.lake/packages/mathlib').mkdir(parents=True)
            (root / 'lake-manifest.json').write_text(json.dumps({'packages': [{'name': 'mathlib', 'type': 'git', 'rev': 'a' * 40}]}))
            self.assertTrue(drop_incompatible_restore(root, exact_hit=False))

    def test_nothing_restored_or_no_manifest_is_a_no_op(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertFalse(drop_incompatible_restore(root, exact_hit=False))
            (root / '.lake').mkdir()
            self.assertFalse(drop_incompatible_restore(root, exact_hit=False))
            self.assertTrue((root / '.lake').exists())

    def test_build_discards_before_sharing_dependencies_and_before_the_fetch(self):
        order = []
        config = configuration(ROOT)
        with tempfile.TemporaryDirectory() as directory, \
             patch('policy_environment.subprocess.check_output', return_value=config['forshor']['ref']), \
             patch('policy_environment.verify_mathlib_cache'), patch('policy_environment.time.sleep'), \
             patch('policy_environment.drop_incompatible_restore', side_effect=lambda r, e: order.append(('drop', e))), \
             patch('policy_environment.share_matching_dependencies', side_effect=lambda *a: order.append('share')), \
             patch('policy_environment.run_with_disk_budget', side_effect=lambda *a, **k: order.append('lake')), \
             patch.dict('os.environ', {'POLICY_FORSHOR_CACHE_HIT': 'true'}):
            build(ROOT, Path(directory), Path(directory) / 'bootstrap.json')
        self.assertEqual(order[0], ('drop', True))
        self.assertLess(order.index(('drop', False)), order.index('share'))
        self.assertLess(order.index('share'), len(order) - 1)
