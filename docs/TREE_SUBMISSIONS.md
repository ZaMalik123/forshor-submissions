# Tree submissions

A policy chooses a Toom-Cook table by operand width, so every call of the recursion at one width uses the same table. A
**tree submission** keeps a policy's bands, each with its own table and C1–C4, and adds a tree that chooses a band per
call (ForShor `ShorLoweringTree`: `.leaf`, `.bands`, or `.node band arity children`). A node of a band whose table has
arity `k` has `2k − 1` children, one per phase-product checkpoint of the table. **Siblings are independent**: each child
is a tree of its own, may name a band of a different arity, stop, or defer to the thresholds, and well-formedness holds
each node only to its own band's `2k − 1`. Nothing in this route restricts, searches or reports trees as if siblings
shared an arity.

The file is `TableGeneration/Submission/Policy.lean` declaring `namespace TreePolicySubmission` and
`def policy : ShorTreeSubmission`. The starter pack ships the template (`evaluation/starter/pack/templates/tree.Policy.lean`,
ForShor's `Submission/TreePolicyTemplate.lean`) and a writer from plain data
(`evaluation/starter/pack/harness/tree_to_template.py`, the same as `evaluation/tree_route/starter.py`).

**Tree submissions are published and ranked like band policies.** A PhaseProduct-board check whose bands the policy
check accepted is publishable; `intake_v2.py --publish-from` publishes it on the PhaseProduct board (`evaluation/tree_route/publish.py`); an order-finding submission takes a tree that is already on that board (it names it as `def phaseProductEntry : String := "<id>"`, and the verifier reuses that tree's `qubits`, `widths`, `full-qubits` and palette results when their module texts and the ForShor commit are the same),
and its rows rank by T, Q and Q × T in the same tables as every other row. See "Publication" below.

## What runs

`scripts/policy_verifier.py` hands a file that opens `namespace TreePolicySubmission` to `evaluation/tree_route/verify.py`
instead of the policy intake. Its stages, in order (the first failure ends the run). A stage is a **rejection** only when
its check positively shows the submission invalid: Lean reports an error located in a file that carries the submission, or a rule
the verifier owns fails on the submission's own content. Every other way a stage can fail is a **stop** (see "What a stop means"):

| Stage | What | When it fails |
|---|---|---|
| `source` | `scripts/ci/policy_source.py`: the token rules of every policy file, then the tree shape (`validate_tree`): only the three template imports (and the full-run or comparator framework beside the selector that needs it), one `namespace TreePolicySubmission` opened after them and closed at the end, one `def policy : ShorTreeSubmission`, no `policy.…` declaration, no `_root_`/`private`/`local`/`scoped`/`mutual`, no attributes; design selectors under the rules a policy's are held to | rejection |
| `kernel` | in a disposable copy of the ForShor checkout, the file becomes `Submission/TreePolicyTemplate.lean`; `lake build TreePolicySubmission forshor_tree_policy_submission` builds ForShor's repo-owned `TreePolicyCheck.lean` on top: C1–C4 per band, the thresholds, `wellFormed`, `#assert_axioms`, and the correctness and order-finding certificates at the submission | rejection for a Lean error in the submitted file or the check built on it; a stop otherwise |
| `document` | `lake exe forshor_tree_policy_submission 2048`: the submission as data (`raw`), its node count and depth, its Lean-model price | stop (deterministic; a tool stop if the process was killed by a signal) |
| `audit` | a generated `TreePolicyAudit.lean` (`evaluation/tree_route/lean_modules.py`): the kernel proves the printed data equals the submitted object | stop (deterministic): the module is the platform's own |
| `mirror` | `evaluation/tree_route/mirror.py` re-derives C1–C4, sortedness and well-formedness from the print in Python; it must agree with Lean | stop (deterministic) |
| `board` | `evaluation/tree_route/board.py`: exact widths, the one-qubit negation, at most 256 bands, and every band through the boards' shared point gate (`export_v2/point_rule.py` `admit_tables`, called by `board.point_gate`), which records its `pointRule`: `dyadic-sto` (0, ∞, ± powers of two and their reciprocals) or `general-kernel` (any other point ForShor's kernel check admits, with the policy check's table contract less its point clause) | rejection (an unknown board is a deterministic stop) |
| `widths` | a generated `TreePolicyWidths.lean` proves by `decide +kernel` the width of every call of the tree | rejection when the kernel does not confirm the widths; a stop otherwise |
| `mirror` (bands) | with `--sto-tree`, the policy check's harness on the bands (`verify.bands_evidence`): the evidence (`verification.stoMirror`) every submission row carries | rejection when the harness rejects the bands; a stop of the harness is worded as on the band route |
| `price` | `evaluation/export_v2/tree_overlay.py`, on the frozen engine's primitives (below) | stop (deterministic) |
| `qubits` | PhaseProduct board: a generated `TreePolicyQubits.lean` proves the priced Q = 2n + e by `decide +kernel` from ForShor's `Shor.Tree.signedPhaseProductQubitsF` | rejection when the kernel does not confirm the count; a stop otherwise |
| `full-qubits` | a generated `TreePolicyFullQubits.lean` proves the live peak of the plain balanced order-finding circuit through the tree (`QubitCount.TreeReferenceBalancedPeakIs`); it names the full board's Q only when the panel prices that circuit (see "Publication") | rejection when the kernel does not confirm the count; a stop otherwise |
| `axioms` | every audited declaration of the generated modules uses only `propext`, `Classical.choice`, `Quot.sound` | rejection (a missing axiom report is a deterministic stop) |

The ForShor checkout must carry the tree route: ForShor's `lean_lib TreePolicySubmission` and
`lean_exe forshor_tree_policy_submission`, so the operational pin in `evaluation/policy-trees.json` must be a ForShor
commit that has them. A checkout that does not match the pin, is dirty, or lacks them ends the route at `setup` with a
deterministic stop ("the platform's setup is inconsistent"), which says nothing about the submission.

**What a stop means.** A stop is never worded as a rejection, and the participant is told what to do. The class comes from the process outcome the
verifier observed (the guard's own record, the exit status of the command) and from Lean's error messages located in the stage's own files, never from a phrase
anywhere in Lean's output or in the file: Lean prints what a submission tells it to, so a message that merely quotes limit wording is not a limit.
A Lean message is read only from the first line of an error located in the stage's own files, and a wording that is not recognised is a tool stop, never a rejection.
`evaluation/tree_route/classify.py` decides the class of a Lean command, `evaluation/tree_route/verify.py` (`Stop`) names the check, and `scripts/policy_verifier.py`
(`tree_stop_check`, `FAULT_SENTENCES`) writes the verifier's sentence at the start of the check's detail; `scripts/ci/notify_submitters.js` (`classify`) and the CLI
(`stop_message`) read that sentence and the check's name only, and both are tested row by row (`scripts/test_notify_submitters.js`, `scripts/test_contributor_cli.py`).

| Stop | Check name | Class | What the participant sees |
|---|---|---|---|
| a time limit: the guard's timeout, or the stage budget used up | `timeout` | limit | "Stopped: time limit reached. This is not a verdict on your policy." |
| a memory limit: the guard's memory cap (when one is set), the system's out-of-memory killer (exit status 137 or -9, or the line Lake logs for a killed child when Lean reports no error), Lean's own memory-limit message in the stage's file, the verifier's own Python running out of memory | `memory` | limit | "Stopped: memory limit reached. This is not a verdict on your policy." |
| Lean's recursion-depth, heartbeat or stack limit; the `document`, `audit` and `mirror` stages failing on the checker's own data; an exception raised again by the same call on the same submission; a pin mismatch or a dirty checkout; no Lean-model price at the board width; a price that claims fewer qubits than the operands; peak extras that differ between the exponent widths; a missing axiom report | `verification` (the stage is in the text) | deterministic | "Verification stopped (deterministic)": running the same submission again gives the same stop, so do not retry unchanged; change the policy if the detail says what, otherwise report it |
| a process that died or was interrupted (a signal, an empty exit), a full disk, a failed fetch, a missing object file, an unknown Lean wording, Lean errors only in files the platform owns, a result file that is missing or unreadable, an exception from the machine (`OSError`, `ImportError`) | `verification` | tool | "Verification could not complete (not a verdict on your policy)": nothing in the policy needs to change; a re-run may help, and if it repeats, report it |
| a Lean error located in the submitted file or in the checks built on it; the source, board and point rules; a mirror that does not accept the bands; forbidden axioms | the stage | rejection | "Rejected: proof check failed" (`kernel`, `widths`, `qubits`, `full-qubits`, `axioms`, `mirror`) or "Rejected: submission not accepted" (`source`, `points`, `board`, `summary`) |

The band and PhaseTripleProduct route reads Lean's limit messages with the same rule (first line of a positioned error in the stage's own file, anchored at the start of the message)
but classes them differently: Lean's recursion-depth and memory messages are a memory limit stop there, and its heartbeat and kernel-time messages are a time limit stop, because that route applies
its own limits per stage. Here the same Lean messages are deterministic stops. See [CHECKER.md](CHECKER.md).

A deterministic stop is framed as "do not retry" so that an author does not spend admission slots (the hourly and daily caps) on
identical re-runs.

**Design selectors.** A tree is one implementation of ForShor's PhaseProduct interface (`PhaseProductLowerer`), so it
takes every selector a policy does (`submittedDesign`, `submittedFullRunDesign`, `submittedPrimitive`,
`submittedComparator`, `submittedHybridApproxCT`, `submittedScaledCatalyticRoute`, `submittedHybridStep3` and
`submittedAqftDriver`; the synthesis methods are fields of `submittedFullRunDesign` (`synthesis`, `dataRotations`,
`workRotations`, `scratchRotations`, `comparatorRotations`, `step1` to `step5`), and a catalytic step's optional
`max_leaf_bits` is part of its value), declared in `namespace TreePolicySubmission` in the same shipped forms. That
includes the two combinations of the streamed comparator with synthesis methods (on the coherent readout, and beside the
approximate-QFT driver). The source gate applies the policy rules to them, ForShor's
`TreePolicyCheck.lean` resolves them and decides the same kernel rules (`Submission/OptIn.lean`), and the printed
document carries the selections in the keys a policy's export uses. Every overlay prices a tree through the PhaseProduct
provider (`export_v2/pp_provider.py`), so the QFT designs, the semiclassical readout, the catalytic phase-product steps,
the HRS-PP-hybrid comparator and the rotation fallback are the same rules with the tree's numbers.

## The price

`export_v2/tree_overlay.py` is an overlay like `qft_overlay.py`: nothing under `evaluation/engine` changes, so the epoch
does not move (`export_v2/pytests/test_tree_overlay.py::test_the_epoch_does_not_move`). It uses the engine's own functions
for everything that carries a number (`level_cost`, `leaf_cost`, the chain of a `bands` subtree, the currency) and only
the recursion is new:

- **PhaseProduct board** (`price_pp`): an explicit node costs its table's level at the common working width plus its
  children, each called on the bits its checkpoint holds (`tree_route/narrow.py`, ForShor `Tree.checkpointWidth`). Q is
  the live peak `2n + extra`, the number the `qubits` stage proves.
- **Full board** (`price_full`): the engine's census of the reference run, with the tree's reserve recurrence deciding
  the balanced splits, the tree applied from its root at every phase-product call. This is the circuit ForShor
  certifies for a tree, as for a band policy: the balanced reference circuit through the tree
  (`TreePolicySubmission.orderFinding_correct_balanced`, `..._semiclassical_balanced`), at the reference layout whose
  sites hold the tree's own split need. `export_v2/pytests/test_tree_certified_circuit.py` rebuilds that circuit's
  layout and sites from ForShor's definitions and requires them to be the priced ones. Q is its live peak, which the
  `full-qubits` stage proves.
- `calibrate_pp` and `calibrate_full` reproduce the engine exactly on band policies (the tree `bands` and the policy
  written out as nodes). Three recorded tree submissions are priced to the bit (`evaluation/tree_route/fixtures/`).
- `panel_tree` is the tree as the results site's policy figure draws it: each node with its band, `k`, table digest,
  width and working width, and its children at their own checkpoint widths.

The T count is evaluated, not proved.

## Publication

A tree is verified and published as a band policy is, with the tree's PhaseProduct provider
(`export_v2/pp_provider.py`) as the only difference. `tree_route.verify` binds the printed document's selections with the
functions a policy's verification uses (`intake_v2.gate_readout_selections`, `bind_readout_route`,
`qualification_record`: the document gates, the readout evidence, the hybrid's census and its pool, the full-board
primitive, the driver) and writes the same `local*Qualification` keys. `intake_v2.publish_verification` (also reached as
`publish_tree_verification`) publishes the record on the path a policy's takes: handle, model and epoch against the live
publisher, the trusted origin of a readout receipt, the archive entry, `publish_v2_with_recovery`, and the request
builders of `export_v2/request.py`. Nothing in the record is trusted: `tree_route/publish.py` re-checks the printed tree
against the digest, the Python mirror, the board rules, the bands' policy-check evidence and the kernel proofs of the
qubit counts, and every selection is bound again from the printed document and the source. Every board and delta is then
priced by `pricing.price_views` from `export_v2/tree_view.py` and mapped with `mapping.panel_of` / `mapping.row_of`.

The HRS-PP-hybrid's and the approximate-QFT driver's theorems are stated for any `PhaseProductLowerer`, a tree's
(`ofTree`) as a band policy's (`ofPolicy`), so a tree that selects either is verified and published on the same rules as a
policy. ForShor's printed document carries, in the hybrid block, the `lowerer` record naming the lowerer instance and the
theorems the census, the core, the circuit and (with a driver) the driver rest on; `export_v2/hybrid_census.bind_lowerer`
binds it as printed and the panel cites it (`fullRun.hybrid.evidence.lowerer`). A selector can be refused by name
by listing it in `pp_provider.TREE_SELECTORS_AWAITING_PROOFS`, which is empty.

- **Rows** are rows like any other (the site's strict row schema), ranked by Q × T with every other row of the board.
- **Panels** carry the tree (`panel.tree`), which the site draws instead of the band ladder. Their `levels` are the tree
  by depth; on the full board the band run's Qualtran gate census and cross-check tiers are absent (a tree's run has none).
- **Qubits.** PhaseProduct board: Q = 2n + e, kernel-checked for the submission (`TreePolicyQubits`), labelled
  kernel-checked; a record that claims it without its proof module is refused. With catalyticB2 the row's Q is the
  primitive's own, not that number, so the panel carries a band policy's label for its Q instead. Full board: the kernel proves the live peak
  of the plain balanced order-finding circuit through the tree, `xW + 8795 + e` (`TreePolicyFullQubits.fullQubits`,
  `QubitCount.TreeReferenceBalancedPeakIs`, both 2048-bit exponent widths), and the check always generates that module. The
  ranked Q is labelled kernel-checked, and the panel carries the module's sha256 as `tree.fullQubitsProof`, only when the
  panel prices that circuit. A tree that prices a design (a readout, a QFT design, catalytic steps, the hybrid, the driver,
  catalyticB2, a synthesis method, a leaf other than the default) prices another circuit: its Q is labelled evaluated, as a band policy's is, and the panel
  names no proof. The site refuses a tree panel that names the proof beside a design, or that prices the plain circuit
  without it.
- **Archive.** The entry records `"route": "tree"` and the same readout, design, synthesis, full-board primitive,
  comparator and driver axes a policy's does.

## Open decisions

- **Per-call tree or width-keyed DAG.** A per-call tree can be exponentially larger than a width-keyed plan of the same
  recursion; the source limit (1,000,000 bytes) bounds what can be submitted.
