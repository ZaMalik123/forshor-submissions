# `intake_v2.py` in GitHub CI (what the job has to do, and nothing more)

`intake_v2.py` is the whole of "a participant's policy becomes a row on the boards". The workflows only have to call it; this page says what it needs and what comes back.

## The call

A submission is the Lean file `TableGeneration/Submission/Policy.lean` (ForShor's PolicyTemplate format, see the starter pack's `templates/Policy.lean`), optionally with a LaTeX summary, `TableGeneration/Submission/summary.tex` (`--summary`; text for people, never compiled or run: see `docs/POLICY_CI.md`). Those are the only files a PR may change:

```sh
python evaluation/intake_v2.py --lean-policy "$POLICY_LEAN" --login "$PR_AUTHOR" --pull "$PR_NUMBER" --head-sha "$PR_HEAD_SHA" --run-id "$GITHUB_RUN_ID" \
  --tree "$STO_TREE" --forshor-tree "$FORSHOR_TREE" --archive "$ARCHIVE_CHECKOUT" --publisher-url "$PUBLISHER_URL" \
  --workdir "$RUNNER_TEMP/intake" --stage-timeout "$POLICY_STAGE_TIMEOUT" --mirror-timeout "$POLICY_MIRROR_TIMEOUT" --out result.json
```
with `PUBLISHER_TOKEN` in the environment (the identity token the publisher's IAM check wants) and `GH_TOKEN` for the archive fetch, as `publish_v2.py` already uses them.

| input | what it is |
|---|---|
| `$POLICY_LEAN` | the participant's `TableGeneration/Submission/Policy.lean` from the PR. It is only compiled by ForShor (after ForShor's lexical gate), never run by us. `--forshor-tree` is required with it. `--policy FILE.json` (site policy JSON: `mode` and `bands`) is the other input, for rehearsals; give exactly one of the two. |
| `$SUMMARY_TEX` | optional: the PR's `TableGeneration/Submission/summary.tex`, with `--lean-policy` only. Checked against `evaluation/summary_tex.py` (regular UTF-8 file, 1 byte to 100 KiB, no control characters but tab/LF/CR), read as bytes, carried in the verification (`summarySource`, `summarySha256`, `summaryBytes`) and archived verbatim. It never reaches Lean, ForShor or the mirror and cannot change the digest. |
| `$PR_AUTHOR`, `$PR_NUMBER`, `$PR_HEAD_SHA` | from the PR event. `forshor` is a reserved handle and is refused. The row is named `<login>_sub<N>`, N assigned by the publisher's ledger. |
| `$STO_TREE` | a **built** Lean tree for the policy check (the STO mirror): this repository. Build it with the targets in `evaluation/policy-trees.json` (`sto_build`: `BandedPolicy`, `BridgeClosure`, `BandedPolicy.Plan`, `Instances.RefPP`, `PTPPlan.Plan`, `PTPCheck.AxiomAudit`); `lake build TableGeneration` alone does not build them. |
| `$FORSHOR_TREE` | a built ForShor checkout at the commit pinned in `evaluation/policy-trees.json` (`lake build PolicySubmission forshor_policy_submission`). Copied per run (it is written into), so use a cache and a copy-on-write or a throwaway checkout. Optional: without it, no row has the `ForShor` tag. |
| `$ARCHIVE_CHECKOUT` | a checkout of the `submission-results` branch (a clone with an `origin` it may push to). With `--publish-from` the policy is archived there first (see "The archive"), then published. Omit only for a local rehearsal. |

The epoch's pins are the ones in this repo's `lake-manifest.json` / `lean-toolchain` and the publisher's `/v2/state` model; a publisher on a different epoch is refused before any Lean runs.

## What it does, and what comes back

Order: reserved handle and epoch check (before any compute) → normalise the policy → STO mirror at exact widths → ForShor's build and printed document (a PhaseProduct policy whose k are all at most 8, when
a ForShor tree is given; always for a Lean submission) → price once → publish through the recovery client (a 409 or a transport error re-reads the live state and refreshes only what depends on it).

| exit | meaning | `result.json` |
|---|---|---|
| 0 | published, or already published | the publisher's answer (`snapshotId`, ...) and `policy` (digest, whether the mirror and ForShor evidence were attached) |
| 1 | refused: the policy does not qualify | `{"refused": true, "stage": ..., "reason": ...}`; stages: `format`, a mirror stage (`threshold`, `report`, `cert`, ...), `forshor`; a reserved handle or epoch mismatch |
| 2 | the run could not complete | `{"failed": true, "stage": ..., "error": ...}`, with `"deterministic": true` when running the same policy again gives the same stop |

Exit 1 is a verdict: Lean reported an error in the submitted file or in a check built on it, or a rule the intake owns failed on the submission's own content. Exit 2 is never a verdict on the policy, and its `error` starts with the words of its class:

* a limit has `stage` `memory` or `timeout`: a command killed by the guard or by the system's out-of-memory killer (exit status 137 or -9), Lean's recursion-depth, memory or heartbeat message read from a positioned error line of a source file, or a stage that would
  start with less than 60 s left before the job deadline (the stage is named). A mirror killed for memory is this class, not a rejection.
* a tool stop is a Lean or lake process that died or reported no positioned error, a missing program, a full disk, an unreachable publisher after retries, or a harness that wrote no record: a re-run may help.
* a deterministic stop begins with the note `[deterministic: running the same submission again gives the same result; ...]`: a pin or operator that does not match the checkout (the platform's setup), a missing audit, a checker and a crosscheck that disagree, or
  a Python exception of the intake raised on the policy it was given. Re-running it unchanged does not help.

Every Lean and lake command is cut from the job deadline: `--stage-timeout` and `--mirror-timeout` are the stage's own limits, each is further cut to the time left until the deadline (`POLICY_JOB_DEADLINE`, or `JOB_STARTED_AT` plus the job limit less the reporting reserve; see `docs/POLICY_CI.md`, "The job deadline"),
and the mirror receives that deadline through `POLICY_JOB_DEADLINE`. A stage that hit its time limit is a `timeout` stop (exit 2): a resource limit, not a mathematical rejection, and it yields no evidence. Most policies take seconds to minutes in the mirror; a
first band of k = 8 takes about 2.4 hours in the report stage when that stage runs, and `check_banded_policy.py --fast` (the intake passes it for both boards) skips that stage so the same policy takes about 2 minutes (see `export_v2/README.md`, "`run-mirror --fast`").
The commands run in their own sessions and no Lean or lake process outlives the intake.

## What the job must also do (not part of the script)

* Run only on the participant's PR with the trusted code from the base repository; the script runs Lean on the policy's data only, but the PR's files must never be executed.
* Cache the two Lean trees (they are several GB and take tens of minutes cold), and set `TMPDIR` to a directory the job controls: a long run can lose a file in the system temporary directory.
* Post `result.json` back on the PR (the CLI follows publication, `./forshor status`). On exit 2 a re-run may help, except for a deterministic stop, which repeats.

## The Lean trees for the submission check

Both boards are checked by ForShor, with the same lexical gate; the STO mirror checks the policy itself. Two trees:

* **The policy check's tree is this repository.** Its `TableGeneration/` holds the policy check, and the harness scripts (`scripts/check_banded_policy.py` and `scripts/check_ptp_policy.py` with `--fast`,
  `PTPPolicyReport.lean`, `ptp_exact_width.py`, `ptp_policy_json_to_lean.py`, `trusted/`) and `PROVENANCE.md` (the evidence records the tree's base from it) live beside it. The PhaseTripleProduct proofs are ForShor's, imported rather than copied.
* **ForShor** is a public clone at the commit `evaluation/policy-trees.json` pins. It builds the participant's file and prints the document the intake reads. The epoch's pin is recorded there and in `PROVENANCE.md`; a checkout at another commit, or with local edits, is a deterministic stop of the platform's setup.

A PhaseTripleProduct file with a few bands goes from the Lean file to a published row in a few minutes (gate, ForShor build and kernel check about half a minute, mirror with `--fast` about a minute); a PhaseProduct file takes minutes in ForShor's build and printed document.

## Open

* A PhaseTripleProduct row carries no `forshorPolicy` record: ForShor has no IR for it, so there is no agreement tier. ForShor's kernel check is still a gate (a failed build with a positioned Lean error is a refusal).

## How the pieces connect (`./forshor check`, the pull-request job, the publish job)

A policy submission is checked by `scripts/verifier.py` (which also checks table-generator submissions): when `TableGeneration/Submission/Policy.lean` declares `namespace PolicySubmission` or
`namespace PTPPolicySubmission` (or `namespace TreePolicySubmission`, which goes to `evaluation/tree_route/verify.py`) it hands over to `scripts/policy_verifier.py`, which refuses any changed file other than `Policy.lean` and the optional `summary.tex` (and a summary alone), validates the summary, runs `evaluation/intake_v2.py --no-publish` and writes the
`table-generation-submission-result.json` (`status`, `phase: "full"`, the checks) and `verification.json` that `./forshor check` and the workflow artifacts already carry.

| Step | Who runs it | What |
|---|---|---|
| `./forshor check` | the participant, on their machine | `scripts/verifier.py` from a checkout of the base commit with the submitted file copied in. `./forshor setup` (and the first `check`) clone and build the two Lean trees named in `evaluation/policy-trees.json` and a Python environment for the engine, under `.git/forshor`. Needs no publisher, no token, no pull request. |
| pull-request job (`table-generation-submission.yml`) | CI, no secrets | the same `scripts/verifier.py` with `FORSHOR_TREE`, `STO_TREE`, `ENGINE_PYTHON` set (and `TABLE_GEN_LOGIN` the PR author); upload `verification.json` with the other artifacts. `--qualify-readout` is added only when the submitted file declares, in its shipped form and read before the build, the measured readout (`scripts/ci/policy_source.py:declared_readout`; an omitted or explicitly default `{ readout := .coherent }` declaration takes the ordinary build, and an unrecognised one is refused before Lean), the HRS-PP-hybrid (`declared_comparator`), a full-run design beside the coherent readout (`declared_coherent_design`) or the full-board primitive (`declared_full_board_primitive`). |
| publish job (`publish-results.yml`, trusted) | CI, with the publisher identity | for a result whose `kind` is `policy`: `python evaluation/intake_v2.py --publish-from verification.json --login "$PR_AUTHOR" --pull "$PR_NUMBER" --head-sha "$PR_HEAD_SHA" --run-id "$RUN_ID" --trusted-origin --publisher-url "$PUBLISHER_URL" --archive "$ARCHIVE_CHECKOUT"` with `PUBLISHER_TOKEN` and a `GH_TOKEN` that can push to `submission-results`. No Lean; archive push and publish take about 10 seconds; everything in the verification is checked again. `--trusted-origin` is how the trusted workflow says where the receipt must have come from: the publisher re-derives this checkout's verification identity and re-fetches the artifact the receipt's `ciVerification` stamp names, and the COMPARISON authorises (`evaluation/export_v2/receipt_origin.py`). It is inert for an ordinary submission -- only a receipt carrying a qualified readout reaches the check. |

## The archive

Every accepted policy is archived on the `submission-results` branch, by the same call that publishes it (`intake_v2.py --publish-from ... --archive CHECKOUT`; `evaluation/archive_policy.py`), **before** the publisher is called: the publisher requires the archive's accepted ids to include the submission's head commit.

* `results/policy-submissions/<head>/Policy.lean` (the submitted file, byte for byte), `summary.tex` (only when the PR has one: byte for byte, never compiled; the publish job fetches it at the head commit and refuses unless the verification carries the same file), `policy.json` (the policy as the boards price it, with its digest) and `verification.json` (the mirror's envelope and ForShor's printed document), and one entry in `leaderboard/policy-submissions.json` (`schema: forshor.policy-archive/v1`; `policy_id` = head commit, `digest`, `mode`, `board`, `sha256` of the file, `summarySha256` (only with a summary), `source{repository, pr_number, github_login, run_id, created_at}`).
* It is a separate index from the table-generation archive's `leaderboard/results.json`: that index's writer (`table_generation_report.js`) drops entries that have no table results, so policy entries must not go in it. `publish_v2._archive_view` reads the union of the two for the accepted ids.
* The source is not taken from the verification (an artifact of the untrusted job) alone: the publish job fetches `Policy.lean` at `--head-sha` from the GitHub contents API and refuses (stage `archive`) unless it equals the verification's `leanSource`.
* Idempotent: the same head and file is a no-op (a re-run after a failed publish adds nothing); the same head with a different file is refused. A push that loses a race is retried from the branch's new tip (4 attempts).
* The job needs `contents: write` on `submission-results` (the checkout must keep an `origin` it can push to; the token goes only into git's per-call environment, as `publish.refresh_archive` does). Branch protection on `submission-results` must allow that identity to push. The tests push to a local bare repository and stub the contents API (a fork pull request's head commit resolves in the base repository, which is what the check relies on).
* The CLI's receipt links to the results page; it carries the archive path and commit in `publication-result.json` under `archive`.

See `docs/POLICY_CI.md` for the workflow and the runner and cache configuration.

