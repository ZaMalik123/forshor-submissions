'use strict';

// Re-run a failed or cancelled submission verification without a person's
// account starting it. A re-run keeps the original run's actor (the
// participant) and the PR author stays the submitter; this workflow makes the
// repository's own token the triggering actor. It never reopens a PR, never
// pushes, and refuses anything that is not the latest failed/cancelled
// verification of a still-open PR at the same head.
const { REPOSITORY_ID, VERIFY } = require('./submission_admission.js');
const REPOSITORY = 'zapatacomputing/forshor-submissions';
const RESTARTABLE = new Set(['failure', 'cancelled', 'timed_out']);

async function restart({ github, context, core, runId, dryRun = false }) {
  const repo = { owner: context.repo.owner, repo: context.repo.repo };
  if (`${repo.owner}/${repo.repo}` !== REPOSITORY || context.payload.repository?.id !== REPOSITORY_ID) {
    throw new Error('Restart is only valid in the company submission repository');
  }
  if (context.eventName !== 'workflow_dispatch' || context.ref !== 'refs/heads/main') throw new Error('Restart must run trusted main code');
  if (!/^[1-9][0-9]{0,15}$/.test(String(runId))) throw new Error('run_id must be a workflow run number');
  const id = Number(runId);

  const run = (await github.rest.actions.getWorkflowRun({ ...repo, run_id: id })).data;
  if (run.repository?.id !== REPOSITORY_ID || run.path !== VERIFY || run.event !== 'pull_request') {
    throw new Error(`Run ${id} is not a Policy submission verification of a pull request`);
  }
  if (run.status !== 'completed' || !RESTARTABLE.has(run.conclusion)) {
    throw new Error(`Run ${id} is ${run.status}/${run.conclusion}; only a completed failed or cancelled run can be restarted`);
  }

  // Fork PRs have an empty run.pull_requests, so find the PR by its exact head.
  const open = await github.paginate(github.rest.pulls.list, { ...repo, state: 'open', base: 'main', per_page: 100 });
  const prs = open.filter((p) => p.head.sha === run.head_sha && p.head.ref === run.head_branch
    && (p.head.repo?.id ?? null) === (run.head_repository?.id ?? null));
  if (prs.length !== 1) throw new Error(`Expected exactly one open PR at head ${run.head_sha.slice(0, 8)} (${run.head_branch}); found ${prs.length}. A closed PR or a newer push is not restarted.`);
  const pr = prs[0];

  const siblings = await github.paginate(github.rest.actions.listWorkflowRuns, { ...repo, workflow_id: run.workflow_id,
    head_sha: run.head_sha, event: 'pull_request', per_page: 100 }, (r) => r.data.workflow_runs);
  const newer = siblings.filter((r) => r.id > run.id && r.head_branch === run.head_branch);
  if (newer.length) throw new Error(`Run ${id} is not the latest verification of this head; newer: ${newer.map((r) => r.html_url).join(', ')}`);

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

module.exports = { restart, RESTARTABLE };
