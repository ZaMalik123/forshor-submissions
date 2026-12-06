# export_v2: the engine's output as contract-v2 documents

This package is the Python half of "engine -> contract". The policy intake (`evaluation/intake_v2.py`) and the publisher call it; no workflow runs its command line. What the contract requires of
these documents is pinned by the tests in `pytests/`, which are the authority relied on here.

It produces ledger-level inputs only: the model, rows **without ranks**, benchmarks, reference curves, panels and evidence.
Ranks, boards, the dashboard and the snapshot id are all derived downstream by a single shared implementation on the
publisher side, so there is no second ranking in Python. `mapping.py` builds the same panels as the publisher's own fixture
builder from the same real engine views; `pytests/test_mapping.py` is the golden test that holds the two equal.

Run from `evaluation/` with the vendored engine's Python environment (`evaluation/engine/requirements.txt`, Python 3.12):

```sh
python -m export_v2 evidence-needed OUT_DIR                      # which planner policies lack valid evidence; writes each as a file
python -m export_v2 run-mirror OUT_DIR --tree PATH               # run that tree's harness on them (needs a BUILT Lean tree)
python -m export_v2 epoch-input OUT.json --publisher-commit SHA --evidence-dir OUT_DIR
python -m export_v2 request OUT.json --policy FILE --evidence-dir DIR --head-sha ... --pull N ...   # one submission
```

A maintainer with a publisher checkout can additionally validate an output document against the publisher's own validator;
that cross-language check is driven from this repository by `pytests/test_engine_backed.py` (see **Tests** below).

## Negation: what the epoch field `negation` means

The epoch model carries `negation: "incrementer"` (no contract change). That label names ForShor's `NegationMethod`, not the engine's
`ConventionSpec.negate` option, and the two vocabularies differ:

| Epoch `negation` | ForShor method | Engine `negate` | What a w-bit negation is charged |
| --- | --- | --- | --- |
| `incrementer` | `oneQubit` | `gidney_circuit` (the default) | complement plus Gidney's one-clean-ancilla increment: Toffoli 12w-28 (even w) / 10w-18 (odd w), CNOT 17w-22 / 17w-5, X 5w-3 / 5w+1 (exact for w >= 7, upper bounds below); ONE clean qubit |
| `scratch` | `scratch` | `legacy` | a w-bit constant-one register plus a Cuccaro adder (Toffoli 2w-3, w+1 clean qubits) |
| none | none | `incrementer` | a flat charge (32 w Toffoli, no CNOT). Selectable, never the default, and it cannot start an epoch (`epoch.negation_label` refuses it) |

At w = 8 / 9 / 2048 the first row gives X / CNOT / Toffoli of 37 / 114 / 68, 46 / 148 / 72 and 10237 / 34794 / 24548, and `scratch` at 2048 gives
6140 / 10233 / 4093 with 2049 clean qubits: ForShor's `negateChargeAt` examples (`Emit/Json/Common.lean`), asserted in
`engine/tests/test_swap001.py`. The mapping lives in `epoch.NEGATION_OF`. The ForShor pin is the one in `evaluation/policy-trees.json` and `PROVENANCE.md`.

The qubit text of the full board's peak (`mapping.peak_label`, `mapping.peak_rule`) is a function of the per-row flag `leanPeak` (default False:
"Lean has not evaluated it on this policy"). It is set per row from `epoch.LEAN_PEAK`, and `build_epoch_input` refuses to export a row whose Q differs from the kernel-checked number there.
PhaseTripleProduct: six board rows (ForShor main, `Peak.Board.Row<id>.peak_oneQubit_exact`: 6405, 7095, 6261, 6342, 6573, 6828); the flag replaces the
engine's "formula, not Lean-proved" qubit label and rule (`mapping.PTP_LEAN_LABEL`, `mapping.ptp_lean_rule`: Q equals ForShor's upper bound
`ptpPeakQubits`, a bound on an existential circuit). PhaseProduct: nine policies (`Shor.QubitCount.PolicyNumeralsBoard.Row<id>Exact.balanced_exact_oneQubit`,
Q = 4095 + 8795 + N), keyed by (row id, ladder) because row 6f7d25984ff8 re-optimises per delta; the flag is a dict (`module`, `n`, `ci`) and the label/rule
say the theorems are in ForShor main at the pin and whether ForShor's CI builds the module (`ci`) or only a developer machine
checked it (13 to 15 GB; library `PolicyNumeralsBoardExactHeavy`). Only the qubit text changes.

## Evidence rules

Evidence is for one policy (its digest: mode and bands, not the display title). A harness record counts only if the harness
accepted it, at exact widths, at the model's width, for the same bands, on the exact policy file the envelope names (the record
carries that file's sha256). **Evidence is valid only for the toolchain it ran on, and an epoch fixes the toolchain**: the Lean
version, the STO base and the ForShor pin must equal the model's. Anything else is reported, never silently used. A planner policy without
valid evidence is **still exported** with `stoMirror: null`, and the page marks it unchecked; a
*submission* without evidence is still refused. The evidence report counts them (`rowsUnchecked`, `policiesWithoutEvidence`). A policy
that does have evidence is exported at every delta, priced there, even where the planner picked another policy (`rowsAdded`): evidence is
about the policy, and only the rotation-synthesis price depends on delta.

## Mirror evidence and how long it takes

Every distinct listed policy is run through the policy check's harnesses (`check_banded_policy.py`, `check_ptp_policy.py`, `--widths exact`) at the epoch's pins (the Lean toolchain, the ForShor pin and the policy check's base), which is what makes the
evidence valid. The envelopes (policy, record, evidence; no logs) are archived under `evidence-archive/`, one folder per epoch.

Report-stage time grows with the first band's `k`: a single-band PhaseProduct policy with k = 2 to 6 takes 5 to 95 s; a PhaseProduct policy whose first band has k = 8 takes about 2.4 hours; a single-band PhaseTripleProduct policy takes 7 s, 23 s and
773 s at k = 3, 4 and 5, and a first band of k = 8 does not finish in 12 hours. The certificate that follows takes 10 to 25 s even at k = 8.

**`run-mirror --fast` (both boards).** Only the harness's report stage is slow: `lean --run` interprets the exact ladder, the census and the formula numbers, while the kernel certificate recomputes `ladderX` itself (`ladder_exact ... := by decide +kernel`).
With `--fast` the checker skips the report, takes the exact ladder from an untrusted Python oracle (`ptp_exact_width` for PhaseTripleProduct, `scripts/exact_width.py`, a transcription of `Tight.lean`, for PhaseProduct) and lets the certificate prove it
(`exact_ladder`, `exact_ladder_at_target`, `chain_contracts_tight`, with `accepted`, every band's table contract), so a wrong ladder or a failed threshold rule makes the certificate fail to build; exact mode only, default off. The k = 5 PhaseTripleProduct
baseline takes 39 s instead of about 820 s with the same 19 audited theorems, statements and axioms, and a PhaseProduct policy that takes 2.4 h in the report stage is accepted in about two minutes with the same ladder. A deliberately wrong Python ladder is rejected at
the certificate (`(kernel) application type mismatch` on the `exact_ladder` theorems). The report is slow because a `State` is a function `Fin k → Fin k → Int` and every operation wraps the previous state in another closure that Lean's interpreter never memoises, so
evaluating a table's `check` doubles in cost about every 10 operations; the kernel shares sub-terms. What `--fast` does not produce: the report's census and formula numbers (diagnostics; the gate-level census theorems are in the certificate), the scan ladder and
the advisory `bands_contract` theorem, and the specific threshold-rejection reason (the certificate simply does not build; the Python mirror names the failed rule afterwards). A false rejection would mean a Python/Lean disagreement; the default path is the fallback.

**Failures that are not verdicts.** A harness stop is reported by its class (see `docs/CLI.md`, "What you see when verification does not pass"); a record with `verdict: incomplete`, or a `rejected` whose stage is `memory` or `timeout`, says nothing about the policy.
Typical causes:

* `PTP.Census.olean does not exist`: `lake build TableGeneration` does not build the PhaseTripleProduct modules; build them by name before running the PhaseTripleProduct harness.
* `certificate does not build ... no such file or directory` in a temporary directory under `/var/folders`: a source file in the harness's temporary workdir disappeared during a run of about 2.4 hours. Set `TMPDIR` to a path outside the system temp area for runs of this length.
* The harness does not start Lean while two or more `lean` processes run: it waits up to `FORSHOR_LEAN_SLOT_WAIT` seconds in total (default 300, at most 3600, `0` switches the wait off) and then stops with a time-limit stop that says another Lean process held the slot.

## Tests

```sh
python -m pytest export_v2/pytests -q                       # mapping, evidence rules, stub harness; tests that price with the engine skip
python -m pytest export_v2/pytests -q --runslow             # also prices real policies (over ten minutes)
```
These need the pinned engine environment and are not run by the hosted maintenance job (which installs pytest only).
`--runslow` additionally runs the cross-language validation in `pytests/test_engine_backed.py` when `FORSHOR_SITE_DIR` points at a
publisher checkout with `node_modules`, and skips it otherwise; it is optional and nothing in this repository depends on it.
The tests live in `pytests/` (no `__init__.py`) on purpose: `python -m unittest discover -s evaluation` must not import the vendored engine.
The harness runner (`run_mirror`) is tested with a stub for speed, plus real records as fixtures.

## The seed that starts from the Kahanamoku-Meyer and Yao tables

The leaderboard starts from the starting policies, built from the tables in the “Parallel sequences” appendix of Kahanamoku-Meyer and Yao (2024) and nothing else. `--kmy-only` (on `evidence-needed`, `run-mirror` and `epoch-input`)
replaces the planner frontier, the baselines and the reference curves by two policies, each the planner's optimum over exactly those tables at n = 2048, delta = 0.01 (`epoch.starting_policies`; a policy is a recursion with thresholds, and these are not Kahanamoku-Meyer and Yao's):
PhaseProduct k = 3 (`forshor_sub1`, also on the full board) and PhaseTripleProduct k = 4 (`forshor_sub2`). The same policy is repriced at every delta. Their creation time is the constant
`STARTING_CREATED_AT`. Benchmarks are empty and the chart series are empty (no cache is read). Every KMY table contains a negation, and the PhaseProduct and PhaseTripleProduct boards price a negation like the full run.

```sh
python -m export_v2 run-mirror OUT --kmy-only --fast --tree BUILT_TREE            # minutes; needs a tree with the --fast harness
python -m export_v2 epoch-input epoch-input.json --kmy-only --publisher-commit SHA --archive-commit SHA --updated-at ISO --evidence-dir OUT
```

Both policies are accepted by the mirror (envelopes under `evidence-archive/`). The seed document is validated once more by the publisher before release.
