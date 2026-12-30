#!/usr/bin/env python3
"""Write the windowed catalog golden corpus: every catalog design on four reference schedules.

108 designs (3 PhaseProduct x 3 PhaseTripleProduct providers x shifted-add 2 x readout 2 x synthesis 3)
on 14x27+143x26, 25-first, a 152-window and a 158-window schedule: 432 rows
{design, schedule, totalT, livePeakQubits, strictQubits, tKind}, priced by the Python windowed pricer.

    python3 scripts/ci/gen_windowed_catalog_golden.py [out.json.gz]
"""
import gzip
import itertools
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'evaluation'))
from evaluation.export_v2 import windowed  # noqa: E402
from evaluation.harness import windowed_auth  # noqa: E402

# Frozen corpus shape: a JSON list of 432 rows, each
#   {"design": {ppProvider, ptpProvider, shiftedAdd, readout, synthesis},
#    "schedule": {"name": <one of SCHEDULE_NAMES>, "runs": [[count, width], ...]},
#    "totalT": int, "livePeakQubits": int, "strictQubits": int, "tKind": "exact" | "expected"}
# Rows are ordered schedule-major, then providers/shifted-add/readout/synthesis as itertools.product yields them.
SCHEDULE_NAMES = ('14x27+143x26', '25-first', '152-window', '158-window')
OUT = ROOT / 'scripts/ci/fixtures/windowed_catalog_golden.json.gz'
SCHEDULES = (
    ('14x27+143x26', ((14, 27), (143, 26))),
    ('25-first', ((1, 25), (15, 27), (141, 26))),
    ('152-window', ((144, 27), (8, 26))),
    ('158-window', ((5, 27), (152, 26), (1, 9))),
)


assert tuple(name for name, _ in SCHEDULES) == SCHEDULE_NAMES


def source(runs, design):
    pairs = ', '.join(f'({c}, {w})' for c, w in runs)
    return (
        'namespace WindowedSubmission\n\n'
        f'def submittedWindows : List (Nat × Nat) := [{pairs}]\n'
        f'def submittedPPProvider : String := "{design["ppProvider"]}"\n'
        f'def submittedPTPProvider : String := "{design["ptpProvider"]}"\n'
        f'def submittedShiftedAdd : Bool := {"true" if design["shiftedAdd"] else "false"}\n'
        f'def submittedSynthesis : String := "{design["synthesis"]}"\n'
        f'def submittedReadout : String := "{design["readout"]}"\n\n'
        'end WindowedSubmission\n').encode()


def rows():
    designs = [dict(ppProvider=pp, ptpProvider=ptp, shiftedAdd=sa, readout=ro, synthesis=sy)
               for pp, ptp, sa, ro, sy in itertools.product(
                   windowed.PP_PROVIDERS, windowed.PTP_PROVIDERS, (False, True),
                   windowed.READOUT_MODES, windowed.SYNTHESIS_METHODS)]
    assert len(designs) == 108
    for name, runs in SCHEDULES:
        for design in designs:
            priced = windowed_auth.price_composable_windowed_design(source(runs, design))
            yield {'design': design, 'schedule': {'name': name, 'runs': [list(r) for r in runs]},
                   'totalT': priced['totalT'], 'livePeakQubits': priced['livePeakQubits'],
                   'strictQubits': priced['strictQubits'], 'tKind': priced['tKind']}


def main(out):
    data = list(rows())
    assert len(data) == 432
    body = json.dumps(data, sort_keys=True, separators=(',', ':')).encode() + b'\n'
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, 'wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0, filename='') as zipped:
        zipped.write(body)
    print(f'{len(data)} rows -> {out}')


if __name__ == '__main__':
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
