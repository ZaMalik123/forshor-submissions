# Contributor CLI

`forshor` is a standalone Python 3.12+ executable in this repository. It has no
third-party Python dependencies. Run it as `./forshor` in the checkout, or copy
the executable into a directory already on your PATH and use `forshor`.
macOS, Linux, and Windows through WSL are supported; hosted evaluation runs on Ubuntu. Git and GitHub CLI are prerequisites.

## Commands

| Command | Behavior |
| --- | --- |
| `./forshor setup` | Authenticate if needed, fetch trusted main, prepare the pinned Lean toolchain, fetch dependency binaries, and build the trusted verifier closure |
| `./forshor setup DIRECTORY` | First clone a fresh checkout into a new directory, then prepare it; run later commands inside that directory |
| `./forshor check` | Verify the current policy file, including uncommitted edits; write local reports under `artifacts/forshor/` |
| `./forshor submit` | Recheck when needed; commit allowed edits, prepare your fork for public submissions, push, create/reuse the PR, and follow its publication |
| `./forshor submit --no-wait` | Submit and print initial status without staying attached |
| `./forshor status` | Inspect the last submission from this checkout |
| `./forshor status --watch` | Resume following queued verification or publication |

`submit --title TEXT` customizes the commit/PR title. `submit` and `status`
accept `--timeout SECONDS` (default one hour) and `--json` (also print the final
machine-readable status record). Interrupting the local watcher does not cancel
hosted jobs. The first setup can be slow; later checks retain compiled dependencies.

## What local checking means

The CLI fetches main from the fixed upstream submission repository, checks all
committed and working changes, then prepares a generated checker checkout inside
the checkout's Git metadata. The verifier, scoring configuration, adapters, and
scientific model come from the fetched main commit. Only the editable submission
file is copied into that checker, with its Lean helpers when the submission is not a policy file.
A policy file may change only `Policy.lean` and `summary.tex`. Symlinks and changes
outside the submission boundary are rejected.

A policy submission may also carry an optional LaTeX summary,
`TableGeneration/Submission/summary.tex`. `check` validates it with the same rules
as the hosted check before anything is built (a regular file, UTF-8, at most
100 KiB, no control characters except tab and line breaks; it cannot be
submitted without a policy, and nothing else may accompany the pair), and
`submit` commits it with the policy when it exists. The CLI never compiles or
renders it. `status` is unchanged.

## Circuit-design options

`check` applies the same design-option rules as the hosted check, so a selector
that will be refused on submission is refused locally first. The options are
declared in the submission's Lean source only: a design key in the table policy
JSON (`readout`, `qft`, `modmul`, `synthesis`, `phase_product`, or a
`submitted*` name) is refused whatever its value, with *table policy JSON cannot
select circuit design options (…); use the supported Lean policy interface*.

The default design is coherent readout, the exact logical QFT, Ross-Selinger
synthesis and one-qubit negation. Leaving `submittedDesign`,
`submittedPrimitive` and `submittedFullRunDesign` out of the file gives exactly
that, and an explicit default declaration is identical to omission. On the
PhaseProduct board a submission may instead declare the semiclassical readout,
`def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }`,
and beside it one per-family QFT design for the full order-finding run,
`def submittedFullRunDesign : Shor.FullRunDesign := …`, setting the `data`,
`work` and `scratch` QFT families. Both are submitted for a score. For such a
file `check` builds ForShor with the readout (`--balanced --readout submitted`)
and checks that the compiled design is the one the file declares; it does not
print a price. The starter pack's `starter.py forshor-doc` prices the measured
document ForShor prints for the file, with the boards' own rules. A design may set only
the QFT families above and the synthesis methods (`synthesis`, the families'
rotation backends and the steps' methods: `.fallback`, `.mixedFallback`,
`.direct`, `.rossSelinger`); a synthesis design is published and ranked as an
expected T (fallback and mixed fallback by the KLMPP mean-T laws, direct by its
measured mean, upper 95%). Any other field, the `exponent` family, or a design
without the readout declaration is refused before anything is built, with a
message that starts *submittedFullRunDesign is not accepted as written* and names
the line and the cause. The standalone synthesis primitives are attested and
priced locally only: hosted intake refuses them, naming the selector, and they
get no score. The one exception is the full-board primitive,
`def submittedPrimitive : Shor.PrimitiveSynthesis := .catalyticB2` in exactly that
shape on the PhaseProduct board: `check` builds such a file with the readout
(`--balanced --readout submitted`) whatever its readout, and it is priced on the full
order-finding board and on its PhaseProduct row. The full option matrix, the QFT design rules and three checked
examples are in the participant starter pack:
`evaluation/starter/pack/SUBMISSION_FORMAT.md`, section 2.

A local snapshot commit is made only inside the generated checker so the trusted
changed-file check has concrete base/head identities. `check` leaves your original
branch, index and source commits alone. A successful receipt includes the fetched
main SHA and digest of all current source files; edited sources or changed main
invalidate that receipt. Preflight-only success is never recorded as full success.
The CLI neither changes protected model files nor substitutes local quantum cost
estimates for hosted Qualtran evaluation.

`submit` commits your allowed working edits. If you are on main or detached HEAD,
it first creates a submission branch. It never force-pushes, merges a PR, or adds
unrelated files. Existing open PRs on the branch are reused. Source changes while
verification/commit is running cause an error before publication is claimed.
After an accepted PR closes, editing the policy and running `submit` creates a
fresh submission branch and PR. Running it again without edits follows the
existing accepted submission instead.

## Forks and source identity

`submit` creates or
reuses your own GitHub fork and pushes there, even when you are a
maintainer. It does not request upstream Write access, rename your remotes, or
change global Git configuration. A checkout cloned from the upstream repository
or from a verified fork is supported. In either case the verifier is fetched
directly from the upstream `main`, never the fork's `main`.

Your fork must belong to the authenticated GitHub account and be linked to this
repository. An unrelated repository with the same name is refused. GitHub API
denials and outages stop the command; they are not treated as a missing fork.
PR discovery includes the fork owner, and status binds the PR to the recorded
fork and exact commit. Identically named branches in other forks cannot be reused.

A read-only user is never silently given Write access or pushed upstream; the
CLI does not change repository visibility.

New branch names select one of four fixed verification queues. Manual
branch names use the first queue. This controls scheduling only; every policy
still goes through the same verification and publication checks.

## Publication and recovery

There are two hosted workflows: Policy submission, then Publish Verified
Results. The publisher's Git head points to main, not the submitted commit.
Both report checks on your PR under **Policy submission**: **Verify submission with
Lean**, then **Estimate resources with Qualtran and publish results**.
If Lean fails, the second check is skipped and the PR stays open.
A failed first check does not always mean your policy is wrong: its run summary names the check that failed. `trees` ("FORSHOR_TREE must name a
built ForShor checkout") means the hosted runner has no prepared Lean trees, which is the hosted setup. `./forshor check` verifies the same file
locally.
When Google confirms publication, the publisher posts links to the accepted
policy and public dashboard, then closes the PR without merging it. A failed
estimation, publication, or final reporting step keeps the second check red;
a maintainer reruns the publisher to recover. A newer commit cannot be closed by an old result.
The CLI therefore matches trusted publication diagnostics against the exact
verifier run ID, attempt, PR number, and submitted SHA. An unrelated success or
a successful job without a publication receipt is never reported as your result.

The PR has one verification status comment per commit, updated in place by *Notify Submitters*:
**Queued — waiting for verification**, **Verifying**, then **Verification passed**, **Rejected: proof check failed**, **Rejected: submission not accepted**,
or the reason verification stopped (below). A rejection of the proof says **Rejected: proof check failed**; a file or format rule failure says **Rejected: submission not accepted**.
Passing verification does not mean publication succeeded: follow the publication check for that next step.
`./forshor status --watch` also distinguishes a waiting verification job from one that has started.
Neither view estimates a queue position or waiting time. Comments follow GitHub's workflow events;
GitHub does not emit `requested` for reruns, so use the CLI or the run page while a rerun is queued.
Its comment updates again when the rerun starts or finishes. New comments mention the author;
GitHub notification delivery depends on their settings, and comment edits should not be relied on for a new notification.

### What you see when verification does not pass

Every failed check falls into one of four classes. The PR comment, `./forshor check`, `./forshor status` and the run summary use the same words for the same class, whichever route
checked the file (tree, band or PhaseTripleProduct policy). Only the class decides what to do.

| Class | What it means | What you see | What to do |
| --- | --- | --- | --- |
| Rejection | The check shows the submission invalid: Lean reports an error in your file, or a check on your own content fails (a rule on the source, the widths, the board, the axioms, the summary file). | **Rejected: proof check failed** or **Rejected: submission not accepted**, with the reason. | Change the policy (or the file) and push a new commit, or run `./forshor submit` again. `./forshor check` runs the same checks locally. |
| Limit | A memory or time limit was reached, or the job ran out of time. | **Stopped: memory limit reached.** or **Stopped: time limit reached.** and **This is not a verdict on your policy.** | You do not need to rewrite the policy because of this message. A maintainer can re-run the verification when more capacity is available; to verify again yourself, push a new commit if your pull request's base is still the tip of `main`, and otherwise open a new submission pull request from the current `main`. |
| Tool stop | A tool or the runner failed: the toolchain or setup, a Lean or lake process that died, an internal error of the verifier, a lost runner. | **Verification could not complete (not a verdict on your policy)** and what happened. | Nothing in the policy needs to change. A re-run may help: ask a maintainer to re-run the run (or push a new commit while your pull request's base is still the tip of `main`), or open a new submission pull request from the current `main`. If it stops the same way again, open an issue. |
| Deterministic stop | The verifier cannot finish on this submission and running it again gives the same stop (for example Lean reaches its recursion or heartbeat limit on a stage of the tree route). | **Verification stopped (deterministic)** and what stopped. | Do not re-run it unchanged: a re-run changes nothing and uses one of your admission slots. Change the policy if the detail says what to change; otherwise report it to the maintainers. |

A memory stop also says **We're working towards supporting submissions that need more memory.** The detail never replaces the class: only the check's own name or the verifier's first sentence makes a
stop, so text that your policy makes Lean print cannot turn a rejection into a stop or a stop into a rejection. A run that ended without a readable result (the runner died, the job was cancelled or could not
start) reads as **Verification could not complete**; an absent result is not enough to diagnose memory exhaustion.

A re-run of a verification keeps the workflow file and the verifier checkout the run started with, and a maintainer's re-run is refused once the verification rules on `main` have changed since your pull request's base.
The comment therefore offers a maintainer's re-run only while the pull request's base is still the tip of `main`; otherwise it tells you to open a new submission pull request from the current `main`. A new commit on an existing pull request keeps the base the pull request was opened from, so it is checked with the verification rules of that `main`, which may be older.
A re-run of **publication** is different: it reuses the accepted verification, so Lean does not run again (see below).

The publisher posts its own **accepted and published** comment with the row name and a "Cite this submission" section:
the policy digest, submission commit, snapshot, ready citation and BibTeX entry. A DOI is assigned when accepted submissions
are deposited after the challenge closes. Publication failures after Lean passes are reported separately.

If Lean rejects a submission, open the printed verification URL, fix the source,
and run `./forshor submit` again. If publication fails after Lean passes, the PR comment
says **Publication could not complete** and **This is not a verdict on your policy**; open
the matching publisher URL. A maintainer re-runs the **Publish Verified Results** run (the
failed publishing job); the accepted verification is reused, so Lean does not run again, and
you have nothing to change. Participants do not need or receive upstream Write access.
Follow recovery with `./forshor status --watch`. Do not repeat Lean just to retry publication.
Already published replay receipts are treated as success without inventing a new snapshot.
If the verification rules on `main` changed while your submission was being verified, the comment
**Verification out of date** says so: open a new submission pull request from the current `main`
(neither a re-run nor a new commit on the old pull request clears it, because both keep its original base).

If a queue is slow or the watcher times out, jobs continue. Resume with `status
--watch`. GitHub API/authentication failures return an error, not an empty success.
If an operation is interrupted after PR creation, re-running `submit` discovers
the matching PR rather than creating a duplicate. Closing a PR does not remove
accepted output from the archive.

Acceptance produces an archived table and recalculated plans. Eligibility depends
on the planner's depth bound; champion replacement and new winning metrics are
separate outcomes. The CLI prints the accepted archive and public dashboard URL.
It does not collect passwords, bypass website authentication, or deploy
frontend code. Contributors refresh the website after publication.

## State and credentials

The CLI stores source digests, PR identity, and publication receipt under the
checkout's Git metadata (`forshor/state.json`). Compiled checker files are stored
there too. Reports and setup/build logs live under ignored `artifacts/forshor/`.
GitHub CLI manages authentication. The CLI does not request or persist raw tokens,
change global Git credential helpers, or create Google service-account keys.
The pinned elan installer runs with `--no-modify-path`; its bin directory is added
only to the tool subprocess environment. Existing toolchain defaults are preserved.
