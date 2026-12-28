"""The windowed live peak and the catalog's site workspaces come from the selected providers.

The peak of a windowed design is the run's base plus the largest helper any phase site needs. The
site workspaces are the helper peaks of the reviewed phase-site DAGs, so the peak must follow the
providers a design selects, not a fixed native value.
"""
import copy
import gzip
import hashlib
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
N, M, LOOKUP = 2048, 2106, 7
# Run layout base (windowed_cost.window_charges): data n+1, work m+1, n, 33 catalysts, the 27-wire window pool,
# and the 2^lookup lookup rows of 2n wires less n. The peak is BASE + the largest helper.
BASE = N + 1 + M + 1 + N + 33 + 27 + 2 * N * 2**LOOKUP - N

DESIGN = ROOT / 'docs/references/windowed.Policy.lean'


def design_source(pp, ptp):
    runs = DESIGN.read_text().replace(
        'end WindowedSubmission',
        f'def submittedPPProvider : String := "{pp}"\n'
        f'def submittedPTPProvider : String := "{ptp}"\n\nend WindowedSubmission')
    return runs.encode()


def pinned_phase_source():
    """TreePeakData.lean at the reviewed ForShor pin, from a checkout named by FORSHOR_PINNED_TREE."""
    candidate = os.environ.get('FORSHOR_PINNED_TREE')
    if not candidate:
        return None
    return subprocess.check_output(
        ['git', '--no-replace-objects', '-C', candidate, 'show',
         f'{windowed.FORSHOR}:ForShor/Extensions/VE2/TreePeakData.lean'],
        encoding='utf-8', timeout=60)


class WindowedPeak(unittest.TestCase):
    def test_catalog_workspaces_are_the_native_dag_by_declaration(self):
        """Runs everywhere: the pin has one phase-site DAG, and every catalog provider names its helper peaks."""
        native = windowed.NATIVE_SITE_WORKSPACES
        self.assertEqual(native, {'U1': 358_579, 'U2': 96_886, 'U5': 358_228})
        self.assertEqual(max(native.values()), NATIVE_PEAK - BASE)
        for name, spec in windowed.PP_PROVIDERS.items():
            self.assertEqual(spec['u2Workspace'], native['U2'], name)
        for name, spec in windowed.PTP_PROVIDERS.items():
            self.assertEqual((spec['u1Workspace'], spec['u5Workspace']), (native['U1'], native['U5']), name)

    def test_native_workspaces_match_pinned_dag(self):
        source = pinned_phase_source()
        if source is None:
            self.skipTest('FORSHOR_PINNED_TREE is unset: the vendored values (windowed.NATIVE_SITE_WORKSPACES/'
                          'NATIVE_SITE_SOURCE) are checked by the always-run test; set it to a ForShor checkout at the '
                          'reviewed pin to compare them with the source')
        self.assertEqual(windowed.NATIVE_SITE_SOURCE['rev'], windowed.FORSHOR)
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), windowed.NATIVE_SITE_SOURCE['sha256'])
        u1, u2, u5 = windowed_cost.phase_workspaces(source)
        self.assertEqual({'U1': u1, 'U2': u2, 'U5': u5}, windowed.NATIVE_SITE_WORKSPACES)
        self.assertEqual(max(u1, u2, u5), windowed_cost.phase_workspace(source))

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
        with gzip.open(gen.OUT) as handle:
            rows = json.load(handle)
        self.assertEqual(len(rows), 432)
        self.assertEqual(len({json.dumps([r['design'], r['schedule']], sort_keys=True) for r in rows}), 432)
        keys = ('totalT', 'livePeakQubits', 'strictQubits', 'tKind')
        for row in rows:
            runs = tuple(map(tuple, row['schedule']['runs']))
            priced = windowed_auth.price_composable_windowed_design(gen.source(runs, row['design']))
            self.assertEqual({k: priced[k] for k in keys}, {k: row[k] for k in keys},
                             (row['schedule']['name'], row['design']))

    def test_other_helper_terms_apply_and_win_when_workspaces_are_small(self):
        """window_charges (windowed_cost.py:112,118): helpers = [workspace, precision-2, 2n+1, 5*compare-n-2] plus,
        per width w, [w-lookup-1, 2^(w//2+1)-2+w-w//2-1]. With every selected workspace tiny, the widest window's
        swap helper wins (16395 at w = 27, 16394 at w = 26), so peak = BASE + that term. Any 152-158 window schedule has a
        window of width >= 26, so the compare term is exercised on window_charges directly (next test)."""
        pp, ptp = copy.deepcopy(windowed.PP_PROVIDERS), copy.deepcopy(windowed.PTP_PROVIDERS)
        pp['shaved-pp'].update(u2Workspace=100)
        ptp['ptp21'].update(u1Workspace=100, u5Workspace=100)
        for runs, term in ((((14, 27), (143, 26)), 16395), (((146, 26), (12, 25)), 16394)):
            from scripts.ci import gen_windowed_catalog_golden as gen
            design = dict(ppProvider='shaved-pp', ptpProvider='ptp21', shiftedAdd=False,
                          readout='semiclassical', synthesis='ross_selinger')
            with patch.dict(windowed_auth.PP_PROVIDERS, pp), patch.dict(windowed_auth.PTP_PROVIDERS, ptp):
                priced = windowed_auth.price_composable_windowed_design(gen.source(runs, design))
            self.assertEqual(priced['livePeakQubits'], BASE + term, runs)
            # the same arithmetic written out: 2^(w//2+1) - 2 + w - w//2 - 1
            w = max(w for _, w in runs)
            self.assertEqual(2**(w // 2 + 1) - 2 + w - w // 2 - 1, term)

    def test_compare_term_wins_for_narrow_windows(self):
        """windowed_cost.py:112: 5*compare-n-2 with compare = n+guard+2 = 2064 is 8270. Narrow windows (the pricer's
        helper for w = 9 is 34) cannot come from a 152-158 window schedule, so call window_charges directly."""
        def peak(workspace):
            return windowed_cost.window_charges((9,) * 10, windowed.IF_N, windowed_auth.NATIVE_PHASES_T, workspace,
                                                windowed_auth.NATIVE_IF_TICKS)[0]
        self.assertEqual(peak(0), BASE + 5 * 2064 - N - 2)
        # the precision and 2n+1 helpers (read from the pricer by raising the workspace to them) lose to it ...
        for smaller in (27, 29, 2 * N + 1):
            self.assertEqual(peak(smaller), peak(0), smaller)
        # ... and a workspace above it wins.
        self.assertEqual(peak(9000), BASE + 9000)


if __name__ == '__main__':
    unittest.main()
