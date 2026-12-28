'use strict';

// Re-run a failed or cancelled submission verification without a person's
// account starting it. A re-run keeps the original run's actor (the
// participant) and the PR author stays the submitter; this workflow makes the
// repository's own token the triggering actor. It never reopens a PR, never
// pushes, and refuses anything that is not the latest failed/cancelled
// verification of a still-open PR at the same head.
//
// List mode takes submission heads instead of one run and re-runs only those
// whose latest verification stopped on a fault of the platform; each of them
// then passes the same checks as a single run. It is a dry run unless asked.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { REPOSITORY_ID, VERIFY, STALE_BASE } = require('./submission_admission.js');
const { retrying } = require('./github_retry.js');
const REPOSITORY = 'zapatacomputing/forshor-submissions';
const RESTARTABLE = new Set(['failure', 'cancelled', 'timed_out']);

const SHA = /^[a-f0-9]{40}$/;
/** A run the checks decline to re-run, as opposed to a call that failed. */
class Refused extends Error {}
// A re-run keeps the original run's workflow file and verifier checkout: besides the verification-identity inputs (verification_identity.py INPUTS) these are the
// files the frozen run reads from its base commit that decide its limits.
const FROZEN_RUN_PATHS = ['.github/workflows/table-generation-submission.yml', '.github/actions'];
const under = (path, roots) => roots.some(root => path === root || path.startsWith(`${root}/`));

/** Paths under `roots` that differ (content, mode or presence) between two commits: the same entries `git ls-tree -r` fingerprints in verification_identity.py. */
async function changedBetween(github, repo, baseSha, mainSha, roots) {
  if (baseSha === mainSha) return [];
  const entries = async sha => {
    const { data } = await github.rest.git.getTree({ ...repo, tree_sha: sha, recursive: 'true' });
    if (data.truncated) throw new Refused(`The file list of ${sha.slice(0, 8)} is too large to compare; not restarting`);
    return new Map(data.tree.filter(e => e.type !== 'tree' && under(e.path, roots)).map(e => [e.path, `${e.mode} ${e.sha}`]));
  };
  const [before, after] = [await entries(baseSha), await entries(mainSha)];
  return [...new Set([...before.keys(), ...after.keys()])].filter(p => before.get(p) !== after.get(p)).sort();
}

/** Only a manual dispatch of main's copy, in the company submission repository. */
function assertTrusted(context, repo) {
  if (`${repo.owner}/${repo.repo}` !== REPOSITORY || context.payload.repository?.id !== REPOSITORY_ID) {
    throw new Error('Restart is only valid in the company submission repository');
  }
  if (context.eventName !== 'workflow_dispatch' || context.ref !== 'refs/heads/main') throw new Error('Restart must run trusted main code');
}

async function restart({ github: client, context, core, runId, dryRun = false, inputs, allowStale = false }) {
  const github = retrying(client, core);
  const repo = { owner: context.repo.owner, repo: context.repo.repo };
  assertTrusted(context, repo);
  if (!/^[1-9][0-9]{0,15}$/.test(String(runId))) throw new Refused('run_id must be a workflow run number');
  const id = Number(runId);

  const run = (await github.rest.actions.getWorkflowRun({ ...repo, run_id: id })).data;
  if (run.repository?.id !== REPOSITORY_ID || run.path !== VERIFY || run.event !== 'pull_request') {
    throw new Refused(`Run ${id} is not a Policy submission verification of a pull request`);
  }
  if (run.status !== 'completed' || !RESTARTABLE.has(run.conclusion)) {
    throw new Refused(`Run ${id} is ${run.status}/${run.conclusion}; only a completed failed or cancelled run can be restarted`);
  }

  // Fork PRs have an empty run.pull_requests, so find the PR by its exact head.
  const open = await github.paginate(github.rest.pulls.list, { ...repo, state: 'open', base: 'main', per_page: 100 });
  const prs = open.filter((p) => p.head.sha === run.head_sha && p.head.ref === run.head_branch
    && (p.head.repo?.id ?? null) === (run.head_repository?.id ?? null));
  if (prs.length !== 1) throw new Refused(`Expected exactly one open PR at head ${run.head_sha.slice(0, 8)} (${run.head_branch}); found ${prs.length}. A closed PR or a newer push is not restarted.`);
  const pr = prs[0];

  const siblings = await github.paginate(github.rest.actions.listWorkflowRuns, { ...repo, workflow_id: run.workflow_id,
    head_sha: run.head_sha, event: 'pull_request', per_page: 100 });
  const newer = siblings.filter((r) => r.id > run.id && r.head_branch === run.head_branch);
  if (newer.length) throw new Refused(`Run ${id} is not the latest verification of this head; newer: ${newer.map((r) => r.html_url).join(', ')}`);

  // The run's base commit is the one the pull request recorded when the run was created (pr.base.sha is not moved by later pushes to main); the
  // verifier checkout and the workflow file are frozen at it. If main's verification inputs have moved, the re-run would verify against the old rules and the
  // publisher would then refuse its result as stale (publication.js `archive`), or it would repeat the old limits: refuse before using a slot.
  if (!Array.isArray(inputs) || !inputs.length || !inputs.every(p => typeof p === 'string' && p)) throw new Refused('The verification inputs list is required');
  const baseSha = pr.base?.sha, mainSha = context.sha;
  if (!SHA.test(baseSha || '') || !SHA.test(mainSha || '')) throw new Refused(`Run ${id}: cannot tell which base commit it started from; not restarting`);
  const moved = await changedBetween(github, repo, baseSha, mainSha, [...inputs, ...FROZEN_RUN_PATHS]);
  const inputsMoved = moved.filter(p => under(p, inputs)), workflowMoved = moved.filter(p => !under(p, inputs));
  // Only a moved verification input makes the result unpublishable. A change to the workflow file or the actions alone does not alter the identity, so the re-run
  // is still publishable (the usual recovery after a pure runner fault): warn that it repeats the old limits, and refuse only on an input change.
  if (workflowMoved.length && !inputsMoved.length && !allowStale) {
    core.warning?.(`Run ${id}: ${workflowMoved.length} workflow file(s) changed on main since base ${baseSha.slice(0, 8)} (${workflowMoved.slice(0, 8).join(', ')}); the re-run keeps the old workflow and its limits.`);
  }
  if (inputsMoved.length && !allowStale) {
    const list = inputsMoved.slice(0, 8).join(', ');
    throw new Refused(`Run ${id} started from base ${baseSha.slice(0, 8)}; main is ${mainSha.slice(0, 8)} and ${inputsMoved.length} verification input(s) changed since `
      + `(${list}). A re-run reuses the old rules and its result could not be published (stale verification). `
      + `Tell ${pr.user.login}: ${STALE_BASE} Or re-run with allow_stale_base (a ForShor-Rust policy is then verified again under main's rules when it is published).`);
  }
  const note = `Run ${id} (attempt ${run.run_attempt}, ${run.conclusion}) for PR #${pr.number} by ${pr.user.login} at ${run.head_sha.slice(0, 8)}.`;
  if (dryRun) {
    core.notice(`Dry run: would restart. ${note}`);
    await core.summary.addHeading('Restart (dry run)').addRaw(`${note}\n\nNothing was re-run.\n`).write();
    return { restarted: false, pr: pr.number };
  }
  await github.rest.actions.reRunWorkflow({ ...repo, run_id: id });
  core.notice(`Restarted. ${note}`);
  await core.summary.addHeading('Restart').addRaw(`${note}\n\nRe-run by the repository token; the submitter stays ${pr.user.login}.\n`).write();
  return { restarted: true, pr: pr.number };
}

const CLASSES = new Set(['rule', 'limit', 'fault', 'wait']);
// The verifier's own words for a failed tool (policy_verifier.py TOOL_FAILED), at the start of a check's detail and not marked deterministic.
const TOOL_FAILURE = /^the verification could not complete \(a tool failed, not a verdict on the policy\): (?!\[deterministic: )/;
const RESULT_FILE = 'table-generation-submission-result.json';
const MAX_ARTIFACT_BYTES = 100e6, MAX_RESULT_BYTES = 1e6;

/** 'rule' | 'limit' | 'fault' | 'wait' from the result's refusal object; without one, 'fault' only when every failed check is the `verification` check reporting a tool failure, else 'unknown'. */
function classOf(result) {
  const refusal = result?.refusal_object;
  if (refusal) return CLASSES.has(refusal.class) ? refusal.class : 'unknown';
  if (result?.status !== 'failure' || !Array.isArray(result.checks)) return 'unknown';
  const failed = result.checks.filter(c => c?.status === 'failure');
  return failed.length && failed.every(c => c.name === 'verification' && TOOL_FAILURE.test(String(c.details))) ? 'fault' : 'unknown';
}

/** The verifier's result of the run's latest attempt. The artifact is data: one named file is read from it to memory, nothing is unpacked. */
async function resultOf(github, repo, run) {
  const { data } = await github.rest.actions.listWorkflowRunArtifacts({ ...repo, run_id: run.id, per_page: 100 });
  const name = `table-generation-submission-${run.id}-${run.run_attempt}`;
  const artifact = data.artifacts.find(a => a.name === name && !a.expired);
  if (!artifact || !(artifact.size_in_bytes <= MAX_ARTIFACT_BYTES)) throw new Error(`no readable artifact ${name}`);
  const zip = await github.rest.actions.downloadArtifact({ ...repo, artifact_id: artifact.id, archive_format: 'zip' });
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'forshor-restart-'));
  try {
    const file = path.join(dir, 'artifact.zip');
    fs.writeFileSync(file, Buffer.from(zip.data));
    return JSON.parse(execFileSync('unzip', ['-p', file, RESULT_FILE], { maxBuffer: MAX_RESULT_BYTES, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }));
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
}

/**
 * For each head, the latest verification of it: re-run (through `restart`, so with all its checks) when its class is `fault`, else skip.
 * Returns [{ head, runId, class, action: 'rerun' | 'skip', why }]; with dryRun (the default) 'rerun' means "would re-run".
 */
async function restartList({ github: client, context, core, heads, runId, dryRun = true, inputs, allowStale = false }) {
  const github = retrying(client, core);
  const repo = { owner: context.repo.owner, repo: context.repo.repo };
  assertTrusted(context, repo);
  if (runId) throw new Error('Give either run_id or heads, not both');
  if (!Array.isArray(heads) || !heads.length || !heads.every(h => SHA.test(h))) throw new Error('heads must be a comma-separated list of commits, each 40 lower-case hex');

  const rows = [], errors = [];
  for (const head of new Set(heads)) {
    let run, cls = 'unknown';
    const row = (action, why) => rows.push({ head, runId: run?.id ?? null, class: cls, action, why });
    // A failed call (not a refusal) costs this head only; the job fails once the report is written.
    const failed = (error) => { errors.push(`${head.slice(0, 8)}: ${error.message}`); row('skip', error.message); };
    try {
      const runs = await github.paginate(github.rest.actions.listWorkflowRuns, { ...repo, workflow_id: path.basename(VERIFY),
        head_sha: head, event: 'pull_request', per_page: 100 });
      run = runs.sort((a, b) => b.id - a.id)[0];
      if (!run) { row('skip', 'no verification run for this head'); continue; }
      if (run.status !== 'completed' || !RESTARTABLE.has(run.conclusion)) {
        row('skip', `latest run is ${run.status}/${run.conclusion}; only a completed failed or cancelled run is re-run`);
        continue;
      }
      let unread = '';
      try { cls = classOf(await resultOf(github, repo, run)); } catch (error) {
        if (error.status >= 400) throw error;   // an HTTP error from the API; an unzip exit code or a parse error is a result that is missing or unreadable
        unread = ` (result not read: ${error.message.split('\n')[0]})`;
      }
      if (cls !== 'fault') { row('skip', `not a platform fault${unread}`); continue; }
      await restart({ github: client, context, core, runId: String(run.id), dryRun, inputs, allowStale });
      row('rerun', dryRun ? 'dry run: would re-run' : 're-run by the repository token');
    } catch (error) {
      if (error instanceof Refused) row('skip', error.message); else failed(error);
    }
  }
  const report = rows.map(r => `${r.action.toUpperCase()} ${r.head.slice(0, 8)} run ${r.runId ?? '-'} [${r.class}] ${r.why}`).join('\n');
  core.notice(report);
  await core.summary.addHeading(dryRun ? 'Restart list (dry run)' : 'Restart list').addCodeBlock(report).write();
  if (errors.length) core.setFailed(`${errors.length} head(s) stopped on a failed call: ${errors.join('; ')}`);
  return rows;
}

module.exports = { restart, restartList, RESTARTABLE, changedBetween };
