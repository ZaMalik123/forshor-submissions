# Policy submission CI

The existing verification and trusted publication jobs serve both submission formats. `PolicySubmission` and `PTPPolicySubmission` select the complete-policy route; other files retain the older table-generator route.

Verification uses trusted base-branch code and full Git history. It builds the public ForShor pin and the in-repository STO targets in `evaluation/policy-trees.json`, then calls the existing verifier with `FORSHOR_TREE`, `STO_TREE`, `ENGINE_PYTHON`, and the GitHub PR author's login. Only the submitted Lean file reaches ForShor's disposable verification tree. No Google publication identity is available in this job.

## Environments and limits

A policy may contain at most **256 bands**, the limit the publisher and the frontend share; `MAX_POLICY_BANDS` in `evaluation/intake_v2.py` is the copy this repository enforces. Local `./forshor check` and hosted verification reject larger policies before the mirror runs (for Lean input, after ForShor extracts the policy). Trusted publication enforces the same limit before resource estimation. The submitted Lean file remains limited to 1,000,000 bytes and to 32 attribute openers (`@[` or `attribute [`; the shipped policies use none, and ForShor's lexical gate rescans the file from every one of them); memory, runtime and publication payload limits still apply independently.

`Warm policy verification environments` builds on trusted `main`, then saves separate ForShor, STO, and Python caches. PR jobs restore only; they never save these caches. The v2 Python environment is separate from the legacy estimator, and uses `evaluation/engine/requirements.txt` with vendored Qualtran. The publisher checkout must include full history so `engineRevision` is the actual last engine change, rather than the shallow checkout's tip.

`POLICY_RUNNER` may name a provisioned Linux runner label. The default is the existing `ubuntu-24.04` private runner. This has 8 GB physical RAM; on disposable GitHub-hosted Linux machines we reclaim unused SDK space (only when less than 40 GiB is free), add 8 GiB swap, and use `LEAN_NUM_THREADS=1`. **This does not satisfy a 16 GB physical RAM guarantee.** Hosted measurements must determine whether it is sufficient for the tested policies; larger policies may need a larger runner. Never perform that machine cleanup on a custom runner.

Bootstrap explicitly fetches the compiled `Mathlib` root. The cache tool does not traverse downstream ForShor/STO roots; requesting those roots silently omits the Mathlib artifacts and causes a source build. It suppresses the automatic whole-library fetch during Lake dependency updates. The two trusted trees share dependency directories only when their manifests pin the same Git source and revision. Relative links preserve this layout in the separate caches. On Linux, disposable verification trees copy project sources and their own build outputs while sharing the trusted job's dependency directory; they do not copy Mathlib again. Those trees and PR jobs never save dependency caches. Bootstrap stops its own build process if free disk falls below 3 GiB, retaining stage timings and available disk space before the runner's log writer fails.

The verification job is bounded to 90 minutes in total, including setup, ForShor, and the STO mirror. The mirror also has a 10-minute overall limit. `POLICY_STAGE_TIMEOUT` is `min(2400 s, time left in the 90-minute job minus a 420 s reserve)`, at least 120 s (the "Compute the Lean budget" step), and is passed to the tree-route verifier as `--timeout`: the total Lean budget of the whole tree route (kernel, document, audit, widths, qubit proofs), and it bounds individual STO replay stages; it is not a separate ForShor deadline. The full-board qubit proof alone took 753 s of an 849 s passing tree route (a k=6 root over k=5 children), so the budget must leave room for larger ones; a re-run reuses the original run's workflow file and so keeps the value it had then. The outer job limit covers the ForShor harness as well. The trusted Qualtran/archive/publication job is bounded to 40 minutes. A resource timeout or exhausted memory is an infrastructure limit, not a mathematical verdict. Timings are retained in the `policy-bootstrap` artifact. The large disposable Lean tree is excluded from result artifacts; `verification.json`, identity, outcomes, and logs are retained.

The shared policy intake gives each mirror replay stage a 12 GiB process-tree memory cap, including checks run locally and any replay during publication. The hosted public-repository Linux runner has 16 GB RAM; the cap leaves headroom for the rest of the job. Replay diagnostics include peak usage, platform, architecture, accounting method and process count at the peak. Linux sums resident and swapped memory; macOS uses `top`'s resident-plus-compressed measure, so cross-platform peaks are not directly equivalent. A policy stopped at the cap has not received a mathematical rejection. Investigate another cap hit before raising it further. The tree route (`evaluation/tree_route/guard.py`) and the band route's own ForShor `lake` commands run every Lean command in its own process group under the stage budget, so a time limit or a stop of the verifier ends `lean` as well as `lake` (a bare `lake` kill used to leave `lean` running). A command killed by the system's out-of-memory killer (exit 137 or -9) is reported as `memory`, not as a refusal of the policy. The guard adds no memory cap by default (Lean's `-M` stays 16384); `POLICY_GUARD_CAP_MB` switches on a cap on the group's resident plus swapped memory, to be set only from the peaks the tree route records (below) and never above the runner's RAM. The tree route's verification record carries `telemetry`: per Lean stage the peak resident, swapped and total MiB and the process count the guard saw (sampled every 0.5 s, so a short spike can be missed; macOS has no swap figure), Lean's `-M` and the guard cap (`capMiB`, null while no cap is set); a stopped run's detail lists the totals. It is data for choosing runner and cap sizes, in no digest and no verdict.

Guard stops carry an explicit `memory` or `timeout` stage through the mirror and verifier result,
including PhaseTripleProduct compilation stops whose compiler output may be truncated.
The PR comment and CLI distinguish these from proof failures. The memory message says
**We're working towards supporting submissions that need more memory.** See [CLI.md](CLI.md)
for queue status and notification behavior.

The verifier clears earlier intake results and accepts success only when this run exits successfully
and writes a new verification receipt. On an invalid policy, `./forshor check` shows the failed
check and its reason; the GitHub run summary and PR comment use the same verifier result. If intake
could not run or wrote no usable result, that is an incomplete verification, not a failed proof.

## Source restrictions before compilation

The trusted `scripts/ci/policy_source.py` filter runs before dependency setup or
verification reuse. Hosted jobs fetch a separate, sparse `controls` checkout
from upstream main because older PR events may retain an earlier scientific
verifier revision without this filter. Local `./forshor check` runs it from the fetched upstream
checker. It applies the existing site-harness restrictions missing from the
upstream shell gate: no build-time commands, effects, metaprogramming, unproved
axioms, native proof shortcuts, compiler overrides, or extra imports. It uses
the existing hardened comment lexer. All 14 archived policy files and shipped
starter Lean templates passed the filter.

The filter also knows the comparator framework (`import ForShor.ShorVerification.Framework.ComparatorChoice`), which
ForShor declares and hosted intake binds, prices through `export_v2.comparator_overlay` and publishes on the
full board. On the PhaseProduct board its three explicit defaults are identical to omission, and they and the
HRS-PP-hybrid's shipped forms are the only reason the file may add that import: `def submittedComparator : Shor.ComparatorChoice :=
.scratch`, `def submittedHybridApproxCT : Shor.HybridApproxCT := {}` and `def submittedScaledCatalyticRoute :
Shor.ScaledCatalyticRoute := .inPlaceMultiply`, each in the same exact shape as the other defaults (one public `def` at
column 0 directly in `namespace PolicySubmission`, once). The hybrid is accepted as `def submittedComparator :
Shor.ComparatorChoice := .hrsPPHybrid` in that shape, and beside it a cutting approximate CT (one literal of cutoff
slots), a route `.leafY`/`.extendedHalf`/`.partialProductKicks` and a `comparator` family in the design. Every other
mention is refused before compilation with a message starting `submittedComparator is not accepted as written: line N`,
naming the cause: a form off the shipped ones (or a cutoff or route without the hybrid); a mis-shaped default (rewrite
it); or a bare mention (delete it). The hybrid takes the readout route's build (`--qualify-readout`,
`--balanced --readout submitted`). Hosted intake repeats the gate (`comparator_declared`), requires the compiled
selection to be the one the file declares (`check_comparator_binding`), binds it through the overlay
(`bind_comparator`, receipt key `localComparatorQualification`). The publisher re-binds it, requires the receipt's
evidence to be the re-derived one, and publishes it on the full board at delta 1e-2 only (`fullRun.hybrid`), ranked on
its own T and qubits, with the selection as the request's `archive.comparator` and the archive entry's `comparator` axis;
its PhaseProduct rows are published at all four deltas. A hybrid has no full-board row at 3e-4, 1e-4 or 1e-6, and its
allowances (cuts, comparator term, design families) must fit the 1e-2 rotation pool: the verifier refuses one that does
not (`check_hybrid_pool`). Lean decides the combinations at build time (`Shor.OptIn` in ForShor's
`Submission/PolicyCheck.lean`). The gate's behaviour on every earlier source is pinned by
`scripts/ci/source_gate_surface.py` (`PRE_COMPARATOR_DIGEST`, `PRE_E10_DIGEST`).

The filter knows the PhaseProduct leaf (`def submittedPhaseLeaf : Shor.PhaseLeaf := ...`, its framework
`import ForShor.ShorVerification.Framework.PhaseLeaf`, admitted with the full-run framework beside a leaf declaration
only), in the same exact shape as the other selectors: one public `def` at column 0 directly in `namespace
PolicySubmission` (or a tree's `TreePolicySubmission`), the value on the line, once, nothing continuing it. Its shipped
values are `.rotations .m` (`.rossSelinger`, the default and identical to omission, `.fallback`, `.mixedFallback`,
`.direct`), `.uniform`, and `.cma ⟨u, s, by decide, by decide, by decide⟩` optionally followed by `(some k)` and a method
(`policy_source.check_leaf_selector`). Every other mention is refused with a message starting `submittedPhaseLeaf is not
accepted as written: line N`, naming the cause; by name: a leaf on PhaseTripleProduct (`R:leaf-ptp`), a method without
`(some k)` (`R:leaf-rest`), a leaf beside `submittedPrimitive := .catalyticB2` (`R:leaf-twice`), and a uniform or cma leaf
beside an approximate-QFT driver, or any leaf beside a driver on the reference multiplication (`R:leaf-aqft`). A declared
leaf (any form but the default) takes the readout route's build (`--qualify-readout`). `.uniform` prints catalyticB2's
selector and is bound, priced and published exactly as `submittedPrimitive := .catalyticB2`. A `.rotations` or `.cma`
leaf prints `submitted_phase_leaf`: hosted intake requires it to be the one the file declares (`check_leaf_binding`),
records it as `localPhaseLeafQualification`, and every other binding rules on the export without it. The publisher
re-derives the record, prices the leaf on every PhaseProduct panel at all four deltas (`panel.leaf`,
`export_v2/pp_leaf_overlay.py`) and every full-run panel (`fullRun.leaf`), and archives it on the entry's `leaf` axis; a
leaf version of tables already published by the same participant is a variant on both boards.

Measured readout evidence carries the verifier pin and the readout rule's sha256. Evidence archived under the earlier
pin (3a2b878, `892db5df…`) stays valid as stored evidence only (`export_v2/readout_pins.py`,
`recorded-readout-evidence-v1`); every new verification names the current pin. The archived evidence is a
closed list read from `submission-results` at `RECORDED_SNAPSHOT`; a receipt archived under the earlier pin after that
snapshot is refused until it is appended.

A source refusal updates the trusted preflight result, so the PR receives a
rejection with its reason and no Lean compilation or Google publication occurs.
The optional summary remains text and is not passed to this filter.

The trusted publisher applies the same filter to the exact file read from
GitHub, including archived/reused verification. This operational guard is
always applied around the mathematical proof cache; it does not change the
Lean theorems, estimator/model pins, epoch, or the archived proof identity.

## Workflow hardening

Every third-party action in `.github/workflows/` and `.github/actions/` is pinned by full commit SHA; `scripts/ci/test_workflow_pins.py` fails on any other `uses:` (local `./` actions excepted) and lists the few tags still awaiting a resolved SHA. `scripts/ci/test_workflow_security.py` holds the boundaries above in place: no `pull_request_target`, no credentials or write scope in a workflow a pull request starts, the verifier checked out at the base commit, every checkout without a persisted token, and the publisher and notifier running `main` code with the downloaded artifact as data.

There is deliberately no separate changed-files allowlist step in the verify workflow. The path filter only decides what triggers a run; the admitted paths are enforced by the verifier (`scripts/policy_verifier.py`) and again by the trusted publisher against GitHub's own file list (`scripts/ci/table_generation_report.js`), so a pull request that edits a workflow or anything else beside the submission surface is refused before anything is published.

## Trusted publication

After GitHub confirms the exact source run and PR files, the publisher checks the artifact's source/run metadata and compares the verification's Lean bytes and author with GitHub. For a policy it calls `intake_v2.py --publish-from` using the isolated v2 engine and short-lived Google identity. That call revalidates evidence, archives the policy on `submission-results`, calculates resource values, and publishes into the existing v2 epoch.

The archive carries a trusted verification receipt. Publisher retries may recover evidence from it if the original Actions artifact has expired; a measured (semiclassical) receipt is the exception, because its trusted origin is re-fetched from that artifact, so after the artifact expires an archived measured submission that was never published stops with a publisher limit instead of completing. Evaluation identity stays bound to the original accepted verification run. Completed evaluations skip the engine and archive steps. Both PR checks remain attached to the source head, and successful publication closes the PR without merging it. Policy comments link to the v2 immutable snapshot and `results/policy-submissions/<head>` archive.

The policy archive is separate from the older `leaderboard/results.json` index. Model changes or any engine change require the epoch migration procedure; ordinary CI wiring must not alter scientific sources or the active model.

## The optional summary (`TableGeneration/Submission/summary.tex`)

A policy submission may carry a LaTeX summary of what the participant did, in one extra file: `TableGeneration/Submission/summary.tex`. It is text for people to read.

* **Admitted paths.** A pull request may change `Policy.lean` and, optionally, exactly `summary.tex`. A pull request that changes only `summary.tex` is refused ("a submission needs a policy"). Every other extra path stays refused: `notes.tex`, anything under `Policy/` other than `.lean` helpers (which a policy submission does not take either), `README`, workflows. The same rule runs in the verify job (`scripts/policy_verifier.py`), in the trusted publish job (`scripts/ci/table_generation_report.js`, `scripts/ci/policy_publication.js`) and in `./forshor` (`forshor`), and the notifier words it in plain language.
* **File rules** (one definition, `evaluation/summary_tex.py`; a violation is a rejection of the file with a message naming the rule, not a verdict on the policy): a regular file (no symlink, no directory); not empty; at most 100 KiB (102,400 bytes: about twenty-five dense pages, ten times anything worth reading, a tenth of the policy file's own limit); valid UTF-8; no control characters except tab, line feed and carriage return (so no NUL).
* **Never executed.** **No workflow or script compiles, renders, includes or runs the LaTeX.** TeX can run shell commands (`\write18`) and read files (`\input{/etc/passwd}`), so the file is only ever read as bytes, stored verbatim and shown as text. It cannot change verification: the policy's digest is computed from the policy alone, and the summary is carried beside it.
* **Flow.** The verify job reads the file from the submission checkout and records `summarySource`, `summarySha256` and `summaryBytes` in `verification.json`. The trusted publish job takes the identity (pull request, head commit, author) from the GitHub API, fetches `summary.tex` at the head commit through the contents API exactly as it does `Policy.lean`, and refuses unless the verification carries the same text, in both directions (a summary on one side only is refused). `evaluation/archive_policy.py` then writes it verbatim to `results/policy-submissions/<head>/summary.tex` on `submission-results`, records `summarySha256` in the index entry, and a re-run is a no-op. The v2 publisher contract and the site are unchanged; a link from the policy dialog to the archived summary is a follow-up.
