# The policy checker (for maintainers)

How a complete policy is checked in Lean, what lives where, and how to run the check by hand. For the participant's side see `README.md`; for the CI that runs it see
[`POLICY_CI.md`](POLICY_CI.md); for the base this repository started from and the pins that decide a result see [`../PROVENANCE.md`](../PROVENANCE.md).

## Two checks

- **The policy check** runs in this repository's own Lean tree. It checks the policy itself: that each band's table satisfies its contract, that the thresholds decrease, that the
  recursion evaluates to the right product at every width, that the exact ladder is the least overflow-free one, and that the threshold rule holds on the recursion the policy takes
  from 2048. Its pieces are `TableGeneration/RecursiveCost/{BandedPolicy,PTPPlan,PTPCheck}`, `TableGeneration/RecursiveCost/PlanCore.lean` and the harnesses in `scripts/`.
- **The pinned public Lean library** builds the participant's `TableGeneration/Submission/Policy.lean` (PhaseProduct) or its PhaseTripleProduct counterpart. That check is the one
  that reaches the compiled circuit.

The PhaseTripleProduct proofs (`Statement`, `Proofs/`, `Main`, namespace `Shor.PTP`) live in the pinned library and are imported here, not copied. This repository holds only the
PhaseTripleProduct planner (`TableGeneration/RecursiveCost/PTPPlan/`), the audit indirection (`PTPCheck/AxiomAudit`), the harnesses, `scripts/PTPAxiomCheck.lean` (the library's theorems
the checker instantiates, plus the planner's own) and `scripts/check_ptp_single_source.py` (fails if this repository grows its own PhaseTripleProduct definitions).

## Build

The Lean targets the policy route builds are `sto_build` in `evaluation/policy-trees.json`:

```
lake exe cache get
lake build TableGeneration.RecursiveCost.BandedPolicy \
           TableGeneration.RecursiveCost.BandedPolicy.BridgeClosure \
           TableGeneration.RecursiveCost.BandedPolicy.Plan \
           TableGeneration.RecursiveCost.BandedPolicy.Instances.RefPP \
           TableGeneration.RecursiveCost.PTPPlan.Plan \
           TableGeneration.RecursiveCost.PTPCheck.AxiomAudit
```

`BridgeClosure` imports most of the pinned library. Measured on an M-series Mac: a cold build of the library took about 7 minutes (peak 7.5 GB) and the modules here
about 4.5 minutes more (peak 5.8 GB). CI warms these environments with `policy-build-cache.yml`.

## Check a policy by hand

```
python3 scripts/check_banded_policy.py policies/ref_pp_2048.json  --target-width 2048 --widths exact --out ref_pp.record.json
python3 scripts/check_ptp_policy.py    policies/ref_ptp_2048.json --target-width 2048 --widths exact --out ref_ptp.record.json
```

Each exits 0 when the policy is accepted, 1 when it is rejected or stopped by a limit, and 3 when the check could not complete (a tool failed, or it stopped in a way that running it again does not change), and writes a record
with a `verdict`: `accepted`, `rejected` or `incomplete`. A rejection names the stage that failed and is reserved for a positioned Lean error in the policy's own generated modules, a failed audit of the replayed
statements, or a rule the checker owns (`threshold`, `widths`, `check`, `cert`, `replay`). A limit is recorded as `rejected` with the stage `memory` or `timeout`, taken from the process outcome the checker observed (the exit status of its
own command, the guard's record) and never from searching the output: Lean's recursion-depth and memory messages are a `memory` stop, its heartbeat and kernel-time messages a `timeout` stop, read only from the first line of a
positioned error of a source file (`error: X.lean:L:C: ...` or `X.lean:L:C: error: ...`); an unrecognised wording, or a failure with no positioned error, is an `incomplete` tool stop, never a rejection. An `incomplete`
record carries `incomplete.kind` (`tool` or `deterministic`), the stage and the reason: a pin that does not match, a missing audit, a checker and a crosscheck that disagree, a Python exception in the checker and a Lean command
that died are such stops. The policy intake and the hosted job turn the record into the classes of [CLI.md](CLI.md) ("What you see when verification does not pass").

Every Lean and lake command a checker runs is cut from the one job deadline (see [POLICY_CI.md](POLICY_CI.md), "The job deadline"; locally there is none and only `--timeout` applies) and runs as the leader of its own session
under `scripts/memcap.py`, which kills the whole session and its descendants on any exit of the checker, so no `lean` or `lake` process outlives it. `scripts/memcap.py` exits 137 if it killed the command (or the system's out-of-memory killer did) and 125
if it could not supervise it. The checkers wait for a free Lean slot (fewer than two `lean` processes on the machine) for at most `FORSHOR_LEAN_SLOT_WAIT` seconds in total: unset gives 300, `0` or a negative number switches the wait off, a value above 3600
is 3600, and a value that is not a plain number (`nan`, `inf`, text) gives 300. The stages (generate Lean, build, kernel check, trusted
kernel replay, axiom and statement audit) are described at the top of each script. Useful options: `--widths scan|exact` (the width rule), `--fast` (skip the interpreted report stage,
which is the slow one for a policy with a large first band), `--cap-gb` (memory cap; kernel replay peaks at about 6 GB per module), `--timeout`, `--workdir` or `--in-place`.

Negative controls, which must be rejected: `policies/threshold_*.json` (except `threshold_scanonly_*`, which pass in exact mode), `policies/faulty_width.json` and
`policies/faulty_point_order.json`. The planner bridge `scripts/plan_from_site.py` generates the seeds under `PlanSeeds/`, which the harness runs; they are not imported by the build.
