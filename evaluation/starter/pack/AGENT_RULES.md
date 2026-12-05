# ForShor submission rules for AI agents

**Purpose**

- This document lists the rules of the `forshor-submissions` harness.
- Use it when you prepare a ForShor challenge submission for a human.
- Each rule has a stable id, `RULE-nnn`.
- Each section groups rules of one kind.
- Tell the human the true state of the work.

## Warnings

WARNING: Do not run a submitted file or a pull request artifact with credentials in the environment (RULE-145).

WARNING: Do not edit any file under `evaluation/engine/` (RULE-148).

WARNING: Run `./forshor submit` only when the human asks you to submit (RULE-143).

CAUTION: A hosted check that fails still uses quota (RULE-137).

CAUTION: A stop is not a refusal and is not a pass (RULE-131).

CAUTION: A local price is a preview, and the boards decide the price (RULE-122).

## Glossary

**Table 1. Glossary**

| Term | Meaning in this document |
|---|---|
| submission | One pull request that adds `Policy.lean` and, optionally, `summary.tex`. |
| policy | The Lean value `def policy`. It lists the bands, the thresholds, and the tables. A tree is a policy of another shape. |
| board | A ranked list with its own score Q times T. The boards are `pp`, `ptp`, and `full`. |
| refusal | A verdict that the submission is not valid. The message starts with `Rejected:`. |
| stop | An end of the check that is not a verdict. A stop is a limit stop, a tool stop, or a deterministic stop. |
| limit | A fixed number that the harness enforces. A limit stop is the stop that follows a time or memory limit. |
| source gate | The text check of `Policy.lean` that runs before Lean compiles the file. |
| selector | A `def` whose name starts with `submitted`, or the name `slicedAdd`. It selects a design option. |

## How to use the rules

1. Read the warnings.
2. Read the sections in order.
3. Use the tables when a rule names a table.
4. Use the checklist at the end before you submit.

Each rule names one action or one fact. A rule that names an `R:` id gives the refusal id that the harness prints. Quote the text of a refusal exactly.

## A. The submission and its files

A submission is one pull request. The harness reads two files from it.

- **RULE-001** Submit one Lean file: `TableGeneration/Submission/Policy.lean`.
- **RULE-002** Add `TableGeneration/Submission/summary.tex` only if the human wants a summary.
- **RULE-003** Send `summary.tex` only together with `Policy.lean`.
- **RULE-004** Change no other file in the pull request.
- **RULE-005** Do not add a helper file under `TableGeneration/Submission/Policy/`.
- **RULE-006** Do not delete or rename `summary.tex`.
- **RULE-007** Make both files regular files. Do not use a symbolic link.
- **RULE-008** Keep `Policy.lean` at 1,000,000 bytes or less.
- **RULE-009** Keep `summary.tex` at 102,400 bytes or less.
- **RULE-010** Do not leave `summary.tex` empty.
- **RULE-011** Write `summary.tex` in valid UTF-8.
- **RULE-012** Use no control character in `summary.tex`, except tab, line feed, and carriage return.
- **RULE-013** Write LaTeX only in `summary.tex`. Do not put LaTeX in `Policy.lean`.
- **RULE-014** Do not use `\input` or `\include` in `summary.tex`. No tool compiles or runs the file.
- **RULE-015** Do not put private reasoning or secrets in `summary.tex`.
- **RULE-016** Do not write a table-generator file. That format is not part of the challenge.
- **RULE-017** Do not submit a policy that your account submitted before.
- **RULE-018** Do not submit from an account with the handle `forshor`. The harness reserves it.
- **RULE-019** Send the pull request from your own fork with `./forshor submit`. Do not push to the upstream `main`.
- **RULE-020** Do not merge the pull request. The publisher closes it and does not merge it.

## B. Boards

The harness ranks each board by the score Q times T. Lower is better. Q is the live-qubit peak. T is the T count. The size is n = 2048 and the failure budget is δ = 0.01.

- **RULE-021** Put a PhaseProduct policy in `namespace PolicySubmission`. The harness prices it on the `pp` board and on the `full` board.
- **RULE-022** Put a PhaseTripleProduct policy in `namespace PTPPolicySubmission`. It enters the `ptp` board.
- **RULE-023** An order-finding submission (full board) must take policies that already exist on the PhaseProduct leaderboard. To add a new policy, submit it to the PhaseProduct challenge first.
- **RULE-024** Put a tree in `namespace TreePolicySubmission`. The harness prices a tree on the `pp` board and on the `full` board.
- **RULE-025** Do not declare widths. The board derives the exact widths.
- **RULE-026** Use the one-qubit negation. Do not set `negation := .scratch`.
- **RULE-027** Use from 1 to 256 bands.
- **RULE-028** Give each band a `k` from 2 to 8.
- **RULE-029** In a tree, give each node of a band `2k − 1` children.
- **RULE-030** In a band policy, list the bands widest first. Make the thresholds strictly decrease.
- **RULE-031** In a band policy, set each threshold so that the band shrinks the width where it applies. Keep `k` at most that width. The stage `threshold` refuses a band that breaks this rule.
- **RULE-032** Prove the conditions C1 to C4 for each band with `decide +kernel`.
- **RULE-033** Write each table so that its program consumes the points in order and restores the registers.
- **RULE-034** Use in a PhaseTripleProduct table only the points 0, infinity, the signed powers of two, and their reciprocals.
- **RULE-035** Use distinct points in a table.

**Table 2. Namespaces, entry points, and boards**

| Namespace | Entry point | Boards |
|---|---|---|
| `PolicySubmission` | `def policy : ShorPolicySubmission` | `pp` and `full` |
| `PTPPolicySubmission` | `def policy : PTP.PTPPolicy` | `ptp` |
| `TreePolicySubmission` | `def policy : ShorTreeSubmission` | `pp` and `full` |

## C. Namespaces, entry points, and the file header

The namespace tells the harness which board the file is for. The entry point is the `def policy`.

- **RULE-036** Declare exactly one of `namespace PolicySubmission` and `namespace PTPPolicySubmission`. Do not declare both.
- **RULE-037** Name the entry point of a PhaseProduct policy `def policy : ShorPolicySubmission`.
- **RULE-038** Name the entry point of a PhaseTripleProduct policy `def policy : PTP.PTPPolicy`.
- **RULE-039** Name the entry point of a tree `def policy : ShorTreeSubmission`. Write it once, at column 0.
- **RULE-040** Put every `import` in the header, before the first command.
- **RULE-041** Give each `import` a module name.
- **RULE-042** Import only the modules of Table 3 that your file type accepts.
- **RULE-043** Start the first command after the imports with `namespace`, `open`, `section`, `end`, `def`, `abbrev`, `theorem`, `lemma`, `example`, `variable`, or `universe`.
- **RULE-044** Open the tree namespace directly after the imports. Open no other namespace in a tree file.
- **RULE-045** End a tree file with one `end TreePolicySubmission`. Write nothing after it.
- **RULE-046** Import `ForShor.ShorVerification.Framework.Policy` in a tree file. Import each module once.
- **RULE-047** Do not use `_root_`, `private`, `mutual`, `include`, `local`, or `scoped` in a tree file.
- **RULE-048** Do not use `@[` in a tree file.
- **RULE-049** Do not declare a name that starts with `policy.` in a tree file.

**Table 3. Approved imports**

| Module | Band policy file | Tree file |
|---|---|---|
| `ForShor.ShorVerification.Framework.Policy` | Always | Required |
| `ForShor.ShorVerification.Framework.ToomCookTable` | Always | Always |
| `ForShor.ShorVerification.Submission.Decide` | Always | Always |
| `ForShor.ShorVerification.Framework.PrimitiveSynthesis` | Always | Only beside `submittedPrimitive` |
| `ForShor.ShorVerification.Implementation.PhaseTripleProduct.Statement` | Always | Not accepted |
| `ForShor.ShorVerification.Framework.FullRunDesign` | Only beside `submittedFullRunDesign` or `submittedPhaseLeaf` | Same |
| `ForShor.ShorVerification.Framework.ComparatorChoice` | Only beside a comparator selector | Same |
| `ForShor.ShorVerification.Framework.AqftDriver` | Only beside `submittedAqftDriver` | Same |
| `ForShor.ShorVerification.Framework.PhaseLeaf` | Only beside `submittedPhaseLeaf` | Same |

## D. Forbidden constructs in `Policy.lean`

The source gate reads the file before the harness compiles it. It refuses every construct in this section. The gate message starts with `Policy.lean line N:`.

- **RULE-050** Do not write a word from Table 4. The refusal text is `Policy.lean line N: WORD is outside the policy source rules`.
- **RULE-051** Do not write a forbidden word in a comment.
- **RULE-052** Do not use `#`, except in the array literal `#[...]`. The refusal text says that the file contains build-time commands.
- **RULE-053** Do not use the escaped identifier marks « and ».
- **RULE-054** Do not use an interpolated string such as `s!"..."`.
- **RULE-055** Use at most 32 attribute openers (`@[` or `attribute [`) in the whole file. The harness counts them in comments and strings too.
- **RULE-056** Write each selector as one `def` at column 0, directly in the board namespace. Use the type that Table 5 names. Write the value on the same line.
- **RULE-057** Put no modifier line and no attribute line directly before a selector.
- **RULE-058** Write each selector once. The refusal text for a second declaration contains `is declared twice`.
- **RULE-059** Do not mention a selector name outside its declaration. The refusal text is `the name is used here but does not declare a selector`.
- **RULE-060** Do not use `abbrev` or an indented `def` for a selector.

**Table 4. Forbidden words**

| Group | Words |
|---|---|
| Run commands | `run_cmd`, `run_meta`, `run_elab`, `run_tac`, `runCmd`, `runTac` |
| Trust escapes | `native_decide`, `ofReduceBool`, `trustCompiler`, `sorry`, `sorryAx`, `admit`, `axiom`, `constant`, `opaque` |
| Unsafe code | `partial`, `unsafe`, `implemented_by`, `extern`, `csimp`, `unsafeBaseIO`, `dbgTrace`, `panic` |
| Initializers and macros | `builtin_initialize`, `initialize`, `macro_rules`, `macro`, `elab_rules`, `elab`, `syntax`, `notation`, `declare_syntax_cat` |
| Declarations | `attribute`, `instance`, `class`, `export`, `deriving`, `command_elab`, `term_elab`, `tactic_elab` |
| Operators | `infixl`, `infixr`, `infix`, `prefix`, `postfix` |
| Options and system | `set_option`, `Lean`, `IO`, `System`, `prelude` |

**Table 5. Selectors, types, and shipped forms**

| Selector | Type | Default form | Other accepted forms | Namespaces for other forms |
|---|---|---|---|---|
| `submittedDesign` | `Shor.SubmissionDesign` | `{ readout := .coherent }` | `{ readout := .semiclassical }`. The `where` form of each is also accepted. | `PolicySubmission`, `TreePolicySubmission` |
| `submittedPrimitive` | `Shor.PrimitiveSynthesis` | `.rossSelinger` | `.catalyticB2` | `PolicySubmission`, `TreePolicySubmission` |
| `submittedFullRunDesign` | `Shor.FullRunDesign` | `.reference` | One structure literal | `PolicySubmission`, `TreePolicySubmission` |
| `submittedComparator` | `Shor.ComparatorChoice` | `.scratch` | `.hrsPPHybrid` | `PolicySubmission`, `TreePolicySubmission` |
| `submittedHybridApproxCT` | `Shor.HybridApproxCT` | `{}` | A literal of cut slots, beside the HRS comparator | `PolicySubmission`, `TreePolicySubmission` |
| `submittedScaledCatalyticRoute` | `Shor.ScaledCatalyticRoute` | `.inPlaceMultiply` | `.leafY`, `.extendedHalf`, or `.partialProductKicks`, beside the HRS comparator | `PolicySubmission`, `TreePolicySubmission` |
| `submittedHybridStep3` | `Shor.HybridStep3` | `.borrowedHelper` | `.flagCarry`, beside the HRS comparator | `PolicySubmission`, `TreePolicySubmission` |
| `submittedAqftDriver` | `Shor.AqftDriver` | `{ }` | One literal of the roles `work`, `dataCarry`, `scratch` | `PolicySubmission`, `TreePolicySubmission` |
| `submittedPhaseLeaf` | `Shor.PhaseLeaf` | `.rotations .rossSelinger` | `.rotations .m`, `.uniform`, or `.cma` | `PolicySubmission`, `TreePolicySubmission` |
| `slicedAdd` | None | `def slicedAdd : Bool := true` | Only that form | `PolicySubmission` |

## E. Design options and declarations

A design option changes the circuit that the harness prices. Declare an option in `Policy.lean` only. The default design needs no declaration.

- **RULE-061** Leave out every selector for the default design. Omission is the safest form.
- **RULE-062** Put no design key in a table policy JSON file. The refusal text is `table policy JSON cannot select circuit design options`.
- **RULE-063** Write an explicit default selector only in the exact form of Table 5. The harness treats it as omission.
- **RULE-064** Declare the semiclassical readout only as `def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }`, or in its `where` form.
- **RULE-065** Do not declare the semiclassical readout in a PhaseTripleProduct file. The refusal text is `readout qualification only supports PhaseProduct`.
- **RULE-066** Do not declare `submittedFullRunDesign` in a PhaseTripleProduct file. This includes the default `.reference`.
- **RULE-067** Do not declare `submittedComparator` in a PhaseTripleProduct file. This includes the default `.scratch`.
- **RULE-068** Declare the semiclassical readout beside every `submittedFullRunDesign`. Two coherent forms are the exception: the `exponent` family alone, and synthesis methods beside the HRS comparator.
- **RULE-069** Set in `submittedFullRunDesign` only the fields `data`, `work`, `scratch`, `step1`, `step2`, `step4`, `step5`, and `synthesis`. Beside the HRS comparator, add `comparator` and the `Rotations` fields.
- **RULE-070** Write `submittedFullRunDesign` as one structure literal. Do not copy another record with `with`.
- **RULE-071** Add `import ForShor.ShorVerification.Framework.FullRunDesign` only beside a `submittedFullRunDesign` declaration or a `submittedPhaseLeaf` declaration.
- **RULE-072** Do not name the `exponent` family beside the semiclassical readout.
- **RULE-073** Do not set `exponentRotations`.
- **RULE-074** Keep the QFT family allowances and the catalytic step allowances together below 5e-3. The synthesis pool at δ = 0.01 is half of δ.
- **RULE-075** Choose a step allowance with a register width from 32 to 64 qubits. Avoid the edge of that range.
- **RULE-076** Do not combine a catalytic step with the HRS comparator. The refusal text contains `sets a catalytic phase-product step`.
- **RULE-077** Do not combine a catalytic step with a synthesis method in one design.
- **RULE-078** Do not combine a catalytic step with `submittedAqftDriver`. The refusal id is `R:aqft-catalytic-step`.
- **RULE-079** Do not combine a catalytic step with `submittedPrimitive`. The refusal id is `R:catalytic-step-primitive`.
- **RULE-080** Do not set a synthesis method on `step4` beside the HRS comparator.
- **RULE-081** Do not set a synthesis method beside `submittedAqftDriver` unless the file declares the HRS comparator. The refusal id is `R:aqft-synthesis`.
- **RULE-082** Do not set the `scratch` role of `submittedAqftDriver` beside the HRS comparator. The refusal id is `R:aqft-hybrid-scratch`.
- **RULE-083** Do not set a driver role and a design family on the same transform. Do not set a driver role and a hybrid cut on the same slot. The refusal id is `R:aqft-stacked`.
- **RULE-084** Do not set the `scratch` QFT family beside the HRS comparator. The refusal id is `R:cmp-scratch-family`.
- **RULE-085** Declare the HRS comparator only as `def submittedComparator : Shor.ComparatorChoice := .hrsPPHybrid`. The refusal text starts with `submittedComparator is not accepted as written`.
- **RULE-086** Add `import ForShor.ShorVerification.Framework.ComparatorChoice` only beside a comparator selector in a form that the gate accepts.
- **RULE-087** Use three selector forms only beside the HRS comparator. They are `submittedHybridApproxCT` with a literal that cuts, `submittedScaledCatalyticRoute` with a route other than `.inPlaceMultiply`, and `submittedHybridStep3` with `.flagCarry`.
- **RULE-088** Declare `submittedAqftDriver` only as one literal that sets `work`, `dataCarry`, or `scratch` to `.exact`, `.classic m`, `.directCT t`, or `.arithmeticCT t`. The refusal text starts with `submittedAqftDriver is not accepted as written`.
- **RULE-089** Add `import ForShor.ShorVerification.Framework.AqftDriver` only beside a `submittedAqftDriver` declaration.
- **RULE-090** Declare `submittedPrimitive` only as `.rossSelinger` (the default) or `.catalyticB2`, in the form `def submittedPrimitive : Shor.PrimitiveSynthesis := .catalyticB2`.
- **RULE-091** Do not declare `.adaptiveB3`. The refusal id is `R:exclusive`.
- **RULE-092** Do not declare `.catalyticB2` beside `submittedAqftDriver`. The refusal id is `R:exclusive`.
- **RULE-093** Declare `submittedPhaseLeaf` only as `.rotations .m`, `.uniform`, or `.cma ⟨u, s, by decide, by decide, by decide⟩`, with an optional `(some k)` and a method. The refusal text starts with `submittedPhaseLeaf is not accepted as written`.
- **RULE-094** Do not declare `submittedPhaseLeaf` in a PhaseTripleProduct file. The refusal id is `R:leaf-ptp`.
- **RULE-095** Name a method for the wide leaves of `.cma` only with `(some k)`. The refusal id is `R:leaf-rest`.
- **RULE-096** Do not write `(some 0)` in a `.cma` leaf. The refusal id is `R:leaf-max-leaf-bits`.
- **RULE-097** Declare no leaf other than the default beside `submittedPrimitive := .catalyticB2`. The refusal id is `R:leaf-twice`.
- **RULE-098** Do not declare a rotations leaf or a `.cma` leaf beside a multiplier topology, a profile, or a `selectiveKick` step. The refusal id is `R:leaf-design`.
- **RULE-099** Do not declare a `.uniform` leaf or a `.cma` leaf beside `submittedAqftDriver`. The refusal id is `R:leaf-aqft`.
- **RULE-100** Do not set an explicit `stepN := some .rossSelinger` beside `.catalyticB2` or the `.uniform` leaf. The refusal id is `R:primitive-default-step`.
- **RULE-101** Do not declare a full-run design beside a leaf on the coherent readout. The refusal id is `R:semiclassical`.
- **RULE-102** Keep the ceiling of a `.cma` leaf below 5e-3. The refusal id is `R:cma-budget`.
- **RULE-103** Declare `slicedAdd` only as `def slicedAdd : Bool := true`, once, in `namespace PolicySubmission`. The refusal id for another form is `R:sliced-form`.
- **RULE-104** Do not declare `slicedAdd` in a PhaseTripleProduct file or in a tree. The refusal ids are `R:sliced-ptp` and `R:sliced-tree`.
- **RULE-105** Do not declare `slicedAdd` beside the HRS comparator, `submittedAqftDriver`, `submittedPrimitive`, `.catalyticB2`, a synthesis method, a catalytic step, or a leaf. The refusal ids are `R:sliced-hybrid`, `R:sliced-aqft`, `R:sliced-primitive`, `R:sliced-full-primitive`, `R:sliced-synthesis`, `R:sliced-phase-step`, and `R:sliced-leaf`.
- **RULE-106** Do not declare `slicedAdd` twice. The refusal id is `R:sliced-twice`.
- **RULE-107** Price a design option at δ = 0.01 only. The harness refuses a design at another δ with `R:design-delta`.
- **RULE-108** Keep every allowance of the HRS comparator inside the rotation pool of δ = 0.01. The refusal id is `R:budget`.
- **RULE-109** Build and check the file that you submit. The compiled design must equal the declared design.

## F. Structural limits

Each limit is a fixed number. Table 6 lists them. The rules in this section tell you what to do about the limits that you control.

- **RULE-110** Keep the attribute openers, the file size, the band count, and `k` inside the limits of Table 6. The harness refuses the file before it checks the proofs.
- **RULE-111** Run at most two Lean processes at the same time on your machine. The band checkers wait for a free slot.
- **RULE-112** Give a long local run a stage limit and a memory cap. Set `TMPDIR` to a directory that you control.
- **RULE-113** Start with a small policy: `k` up to 6 and few bands. A PhaseProduct policy with a first band of `k` = 8 needs about 2.4 hours in the report stage.
- **RULE-114** Keep a table policy JSON file at 2,000,000 bytes or less. Put at most 8 policies in the file. Use a name of at most 200 characters. These limits apply to local pricing only.

**Table 6. Limits**

| Limit | Value |
|---|---|
| `Policy.lean` size | 1,000,000 bytes |
| `summary.tex` size | 102,400 bytes |
| Bands in one policy | 1 to 256 |
| `k` of one band | 2 to 8 |
| Attribute openers (`@[`, `attribute [`) | At most 32 |
| Hosted checks active for one account | 1 |
| Hosted checks in a rolling hour | 6 |
| Hosted checks in a rolling day | 20 |
| Hosted verification job | 90 minutes |
| One Lean stage | 2400 seconds, and less when the job deadline is closer |
| Mirror replay stage | 600 seconds |
| Mirror replay memory | 12 GiB |
| Publication job | 40 minutes |
| Table policy JSON file (local pricing) | 2,000,000 bytes, 8 policies, 200 characters in a name |

## G. Pricing conventions

The boards price at fixed conventions. Do not state or use a number that contradicts them.

- **RULE-115** Use the failure budget δ = 0.01 only. Do not select another δ.
- **RULE-116** Price a rotation with the Ross–Selinger mean of 3.075 log2(1/ε) + 0.86 T. Use ε = 0.5 δ / R for R rotations.
- **RULE-117** Never price a rotation at a flat 11 T.
- **RULE-118** Say that every T count is counted in Python with Qualtran and is not proved in Lean.
- **RULE-119** Say that Q is the live-qubit peak. Say that Q is a formula over the policy widths and is not proved in Lean for this policy.
- **RULE-120** Say that a synthesis method gives an expected T, which the harness prices and does not prove in Lean. For mixed fallback, state the fresh-draw assumption.
- **RULE-121** Do not replace the engine or Qualtran in the starter pack. Do not run `pip install qualtran`.
- **RULE-122** Treat a local price as a preview. The boards price the policy again with the same engine, and their numbers count.

## H. Outcomes and what to do

A check that does not pass ends in one of four outcomes. Table 7 gives the words that you see. The words are the same in the pull request comment, in `./forshor check`, and in the run summary.

- **RULE-123** Decide the outcome from the first words of the message. Do not decide it from the detail text. A refusal starts with `Rejected:`.
- **RULE-124** After a refusal, change the policy or the file. Then run `./forshor check` again.
- **RULE-125** After a limit stop, do not rewrite the policy because of the message.
- **RULE-126** After a limit stop, push another commit or ask a maintainer to run the check again.
- **RULE-127** After a tool stop, change nothing in the policy. Run the check again.
- **RULE-128** After a second tool stop with the same message, tell the human to open an issue.
- **RULE-129** After a deterministic stop, do not run the same submission again.
- **RULE-130** After a deterministic stop, change the policy only if the detail says what to change. Otherwise report the stop to the maintainers.
- **RULE-131** Do not report a stop as a refusal. Do not report a stop as a pass.
- **RULE-132** After `Verification out of date`, push another commit. A re-run cannot clear this message.
- **RULE-133** After `Publication could not complete`, change nothing and do not run Lean again. A maintainer runs the publisher again.
- **RULE-134** After `Not published: you already submitted this policy`, do not submit the same policy again.

**Table 7. The four outcomes**

| Outcome | Words that you see | What it means | What you do |
|---|---|---|---|
| Refusal | `Rejected: proof check failed` or `Rejected: submission not accepted` | The submission is not valid. | Change the policy or the file. Check again. |
| Limit stop | `Stopped: memory limit reached.` or `Stopped: time limit reached.` | A time or memory limit ended the run. It is not a verdict. | Do not rewrite the policy. Push another commit or ask a maintainer. |
| Tool stop | `Verification could not complete (not a verdict on your policy)` | A tool or the runner failed. It is not a verdict. | Change nothing. Run again. Open an issue after a second stop. |
| Deterministic stop | `Verification stopped (deterministic)` | The same submission always gives the same stop. It is not a verdict. | Do not run it again unchanged. Change the policy if the detail says so. Otherwise report it. |

## I. Quota and base freshness

The harness counts hosted checks for each GitHub account. Local checks are not counted.

- **RULE-135** Keep at most one hosted check active for the account.
- **RULE-136** Start at most 6 hosted checks in one rolling hour. Start at most 20 in one rolling day.
- **RULE-137** Count every pushed commit and every re-run as one hosted check. A check that fails later still uses quota.
- **RULE-138** Run `./forshor check` as often as you need. Quota does not limit local checks.
- **RULE-139** After `Not started: submission limit reached`, wait for the time in the message. Do not open another account.
- **RULE-140** After `Not started: the admission check did not finish`, do not change the policy. Run the check again.
- **RULE-141** Run `./forshor check` again when the upstream `main` changes. `./forshor submit` checks again when the base or the files change.
- **RULE-142** Push a fresh pull request commit when the verification rules on `main` change. A re-run keeps the old base and cannot clear a stale base.
- **RULE-143** Run `./forshor submit` only when the human asks you to submit. A submission is public. It uses quota of the account of the human.
- **RULE-144** Do not edit a workflow file, a script, or any file outside the two submission files in the pull request.

## J. Actions that you must never do

These rules protect the live challenge and the human. Each rule applies for the whole task.

- **RULE-145** Do not run a submitted file or a pull request artifact with credentials in the environment.
- **RULE-146** Run a policy that you did not write only in a disposable VM or container.
- **RULE-147** Do not add `pull_request_target` or a step that runs pull request code with credentials.
- **RULE-148** Do not edit any file under `evaluation/engine/`. A change there changes the model identifier, and the publisher refuses the change.
- **RULE-149** Do not edit `evaluation/export_v2/evidence-archive/`, `TableGeneration/Policies/Accepted`, `TableGeneration/BestKnown.lean`, `leaderboard/`, or `BENCHMARK.md`. Do not edit the `submission-results` branch.
- **RULE-150** Do not edit the verifier, the source gate, or any file that the verification identity lists. The harness uses its own trusted copy.
- **RULE-151** Do not edit any ForShor file other than the template that you submit.
- **RULE-152** Do not submit bare tables. A submission is a full policy with thresholds.
- **RULE-153** Do not say that a result is proved in Lean unless a Lean check of that exact file passed.
- **RULE-154** Do not offer a local-only option as a way to score. Do not present its local number as a board number.
- **RULE-155** Do not quote the T of a synthesis method as a worst case. It is an expected T.
- **RULE-156** Do not claim a rank. The boards decide the rank after publication.

## K. Local commands

Table 8 lists the local commands. It states what each command proves and what it does not prove.

- **RULE-157** Run `python starter.py examples --check` once after you install the pack.
- **RULE-158** Run `./forshor setup` once in the submissions checkout. Do this before the first `./forshor check`.
- **RULE-159** Run `./forshor check` before `./forshor submit`. Pricing and template generation are not proof checks.
- **RULE-160** Run `./forshor check --hosted-limits` to stop at the time budgets of the hosted check. The default local check has no time limit.
- **RULE-161** Read the failed stage and the reason when a check fails. Then read `artifacts/forshor/verification/table-generation-summary.md`.
- **RULE-162** Use `./forshor status` to follow the hosted check of the last submission.
- **RULE-163** Use `./forshor submit --no-wait` when you do not want to wait for the hosted check.
- **RULE-164** Price a band policy with `starter.py price`. It does not price a tree.
- **RULE-165** Do not use `starter.py price` for a design option. It prices the tables under the default design only.

**Table 8. Local commands**

| Command | What it proves | What it does not prove |
|---|---|---|
| `python starter.py examples --check` | The pack installs and its engine reproduces the shipped examples. | Nothing about your policy. |
| `python starter.py price FILE` | The Python price: T, Q, Q times T, and the exact widths. | It does not verify the policy. It prices band policies only, under the default design. |
| `python starter.py template FILE --out Policy.lean` | It writes a `Policy.lean` from a table policy. | It is not a proof check. |
| `python starter.py forshor-doc FILE` | The price of the document that ForShor printed for the file. | It does not verify the file. It does not price the streamed comparator. |
| `./forshor setup` | The pinned Lean and the trusted verifier build. | Nothing about your policy. |
| `./forshor check` | The source gate, the Lean build, the policy check, and the summary rules pass on your machine. | It does not use quota. It does not publish. It does not give a rank. |
| `./forshor check --hosted-limits` | The same checks, stopped at the hosted time budgets. | It does not use quota. It does not publish. |
| `./forshor submit` | It opens the pull request for the hosted check. | A pass of the hosted check is not a publication. |
| `./forshor status` | The state of the last submission. | It does not change the submission. |

## L. What you tell the human

Report the true state. Do not round a result up.

- **RULE-166** Give the human the policy file, the exact commands that you ran, and the exact output of each command.
- **RULE-167** Give the build date of the starter pack. It is in `MANIFEST.json`.
- **RULE-168** Say which checks you ran and which checks you did not run.
- **RULE-169** Say that `starter.py price` runs Python only and does not verify the policy.
- **RULE-170** Say that `./forshor check` runs the checks that the hosted verification runs.
- **RULE-171** Say that a pass of the hosted check is not yet a publication. Follow the publication check.
- **RULE-172** Give the failure message in the exact words of the harness. Name the outcome: refusal, limit stop, tool stop, or deterministic stop.
- **RULE-173** State when a number is an expected T. State when a result is not proved in Lean.
- **RULE-174** Name what you reused. Credit a policy of the pack, a leaderboard policy, or a published table.
- **RULE-175** Follow the instructions of the `forshor-submissions` repository when they differ from this document.

## Before you submit

1. Confirm that the human asks you to submit (RULE-143).
2. Check that the pull request changes only `Policy.lean` and, if wanted, `summary.tex` (RULE-004).
3. Check that the file declares one board namespace (RULE-036).
4. Check the file sizes against Table 6 (RULE-008).
5. Check that the source has no word from Table 4 (RULE-050).
6. Check that every selector is omitted or is in a form of Table 5 (RULE-056).
7. Check that each band has `k` from 2 to 8 and that the thresholds strictly decrease (RULE-028).
8. Check that the file declares no widths and no scratch negation (RULE-025).
9. Check that an order-finding submission (full board) takes policies that already exist on the PhaseProduct leaderboard (RULE-023).
10. For a new policy, submit it to the PhaseProduct challenge first (RULE-023).
11. Check that every price uses δ = 0.01 and no flat 11 T per rotation (RULE-117).
12. Run `./forshor check` and read the whole result (RULE-159).
13. Check that the quota of the account allows one more hosted check (RULE-136).
14. Run `./forshor submit` only after every step above passes (RULE-143).
15. Tell the human the outcome, the exact message, and the checks that you did not run (RULE-168).
