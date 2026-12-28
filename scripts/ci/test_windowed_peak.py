"""The windowed live peak and the catalog's site workspaces come from the selected providers.

The peak of a windowed design is the run's base plus the largest helper any phase site needs. The
site workspaces are the helper peaks of the reviewed phase-site DAGs, so the peak must follow the
providers a design selects, not a fixed native value.
"""
import copy
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
from evaluation.export_v2 import windowed
from evaluation.harness import windowed_auth, windowed_cost

NATIVE_PEAK = 887_083
BASE = 6237 + 27 + 522_240  # RunLayout base under the reference schedule (peak = BASE + helper)
DESIGN = ROOT / 'docs/references/windowed.Policy.lean'


def design_source(pp, ptp):
    runs = DESIGN.read_text().replace(
        'end WindowedSubmission',
        f'def submittedPPProvider : String := "{pp}"\n'
        f'def submittedPTPProvider : String := "{ptp}"\n\nend WindowedSubmission')
    return runs.encode()


def pinned_phase_source():
    """TreePeakData.lean at the reviewed ForShor pin, from a checkout named by FORSHOR_PINNED_TREE."""
    candidates = [os.environ.get('FORSHOR_PINNED_TREE')]
    for candidate in filter(None, candidates):
        try:
            return subprocess.check_output(
                ['git', '--no-replace-objects', '-C', candidate, 'show',
                 f'{windowed.FORSHOR}:ForShor/Extensions/VE2/TreePeakData.lean'],
                encoding='utf-8', timeout=60)
        except (OSError, subprocess.CalledProcessError):
            continue
    return None


class WindowedPeak(unittest.TestCase):
    def test_catalog_workspace_matches_pinned_dag(self):
        source = pinned_phase_source()
        if source is None:
            self.skipTest('set FORSHOR_PINNED_TREE to a ForShor checkout holding the reviewed pin')
        u1, u2, u5 = windowed_cost.phase_workspaces(source)
        self.assertEqual(max(u1, u2, u5), windowed_cost.phase_workspace(source))
        # The reviewed pin carries one selected phase-site DAG per role; every catalog provider names it.
        for name, spec in windowed.PP_PROVIDERS.items():
            self.assertEqual(spec['u2Workspace'], u2, name)
        for name, spec in windowed.PTP_PROVIDERS.items():
            self.assertEqual((spec['u1Workspace'], spec['u5Workspace']), (u1, u5), name)

    def test_peak_uses_selected_max(self):
        base_catalog = windowed_auth.price_composable_windowed_design(design_source('shaved-pp', 'ptp21'))
        spec_pp, spec_ptp = windowed.PP_PROVIDERS['shaved-pp'], windowed.PTP_PROVIDERS['ptp21']
        selected = max(spec_pp['u2Workspace'], spec_ptp['u1Workspace'], spec_ptp['u5Workspace'])
        self.assertEqual(base_catalog['livePeakQubits'], BASE + selected)
        # A selected provider that needs more than the native helper raises the peak ...
        for key, role, value in (('shaved-pp', 'u2Workspace', 500_000), ('ptp21', 'u5Workspace', 600_000)):
            pp, ptp = copy.deepcopy(windowed.PP_PROVIDERS), copy.deepcopy(windowed.PTP_PROVIDERS)
            (pp if key in pp else ptp)[key][role] = value
            with patch.dict(windowed_auth.PP_PROVIDERS, pp), patch.dict(windowed_auth.PTP_PROVIDERS, ptp):
                priced = windowed_auth.price_composable_windowed_design(design_source('shaved-pp', 'ptp21'))
            self.assertEqual(priced['livePeakQubits'], BASE + value, role)
        # ... and a provider that is not selected does not.
        pp = copy.deepcopy(windowed.PP_PROVIDERS)
        pp['shaved-tree-pp']['u2Workspace'] = 900_000
        with patch.dict(windowed_auth.PP_PROVIDERS, pp):
            priced = windowed_auth.price_composable_windowed_design(design_source('shaved-pp', 'ptp21'))
        self.assertEqual(priced['livePeakQubits'], BASE + selected)

    def test_native_peak_unchanged(self):
        priced = windowed_auth.price_composable_windowed_design(DESIGN.read_bytes())
        self.assertEqual(priced['livePeakQubits'], NATIVE_PEAK)

    def test_golden_corpus_matches_the_pricer(self):
        from scripts.ci import gen_windowed_catalog_golden as gen
        rows = json.load(gzip.open(gen.OUT))
        self.assertEqual(len(rows), 432)
        self.assertEqual(len({json.dumps([r['design'], r['schedule']], sort_keys=True) for r in rows}), 432)
        for row in rows[::108]:  # one row per schedule, repriced
            runs = tuple(map(tuple, row['schedule']['runs']))
            priced = windowed_auth.price_composable_windowed_design(gen.source(runs, row['design']))
            self.assertEqual({k: priced[k] for k in ('totalT', 'livePeakQubits', 'strictQubits', 'tKind')},
                             {k: row[k] for k in ('totalT', 'livePeakQubits', 'strictQubits', 'tKind')})


if __name__ == '__main__':
    unittest.main()
