'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const { restart } = require('./ci/restart_submission.js');
const { REPOSITORY_ID, VERIFY } = require('./ci/submission_admission.js');
const HEAD = 'a'.repeat(40), BRANCH = 'submission/q1/x', FORK = 777;

function rig(over = {}) {
  const run = { id: 50, workflow_id: 100, path: VERIFY, event: 'pull_request', status: 'completed', conclusion: 'failure',
    run_attempt: 1, head_sha: HEAD, head_branch: BRANCH, head_repository: { id: FORK }, repository: { id: REPOSITORY_ID },
    html_url: 'https://github.com/r/50', ...over.run };
  const pr = { number: 9, user: { login: 'participant' }, head: { sha: HEAD, ref: BRANCH, repo: { id: FORK } }, ...over.pr };
  const calls = [], notices = [];
  const summary = { addHeading() { return this; }, addRaw() { return this; }, async write() {} };
  const github = { // as octokit does: a search-style response ({ workflow_runs }) is flattened to its array before any mapper sees it
    paginate: async (f, p, map) => { const r = await f(p); const items = Array.isArray(r) ? r : r.data.workflow_runs; return map ? map({ data: items }) : items; }, rest: {
    actions: {
      getWorkflowRun: async () => ({ data: run }),
      listWorkflowRuns: async () => ({ data: { workflow_runs: over.siblings || [run] } }),
      reRunWorkflow: async (p) => { calls.push(p); },
    },
    pulls: { list: async () => over.prs || [pr] },
  } };
  const context = { eventName: 'workflow_dispatch', ref: 'refs/heads/main', repo: { owner: 'zapatacomputing', repo: 'forshor-submissions' },
    payload: { repository: { id: REPOSITORY_ID } }, ...over.context };
  return { github, context, core: { summary, notice: (m) => notices.push(m) }, calls, notices };
}
const go = (r, extra = {}) => restart({ github: r.github, context: r.context, core: r.core, runId: '50', ...extra });

test('re-runs the latest failed run of an open PR at the same head', async () => {
  const r = rig();
  assert.deepEqual(await go(r), { restarted: true, pr: 9 });
  assert.deepEqual(r.calls, [{ owner: 'zapatacomputing', repo: 'forshor-submissions', run_id: 50 }]);
});
test('cancelled and timed-out runs are restartable', async () => {
  for (const conclusion of ['cancelled', 'timed_out']) { const r = rig({ run: { conclusion } }); assert.equal((await go(r)).restarted, true); }
});
test('a dry run checks everything and re-runs nothing', async () => {
  const r = rig();
  assert.deepEqual(await go(r, { dryRun: true }), { restarted: false, pr: 9 });
  assert.equal(r.calls.length, 0);
});
test('refuses a run that is not a completed failure', async () => {
  for (const run of [{ conclusion: 'success' }, { status: 'in_progress', conclusion: null }, { conclusion: 'skipped' }]) {
    const r = rig({ run }); await assert.rejects(go(r), /only a completed failed or cancelled run/); assert.equal(r.calls.length, 0);
  }
});
test('refuses another workflow, another event, or another repository', async () => {
  for (const run of [{ path: '.github/workflows/other.yml' }, { event: 'workflow_dispatch' }, { repository: { id: 1 } }]) {
    const r = rig({ run }); await assert.rejects(go(r), /not a Policy submission verification/); assert.equal(r.calls.length, 0);
  }
});
test('refuses when the PR is closed, pushed past the run, or from another head repository', async () => {
  for (const o of [{ prs: [] }, { pr: { head: { sha: 'b'.repeat(40), ref: BRANCH, repo: { id: FORK } } } },
    { pr: { head: { sha: HEAD, ref: BRANCH, repo: { id: 1 } } } }, { pr: { head: { sha: HEAD, ref: 'other', repo: { id: FORK } } } }]) {
    const r = rig(o); await assert.rejects(go(r), /exactly one open PR/); assert.equal(r.calls.length, 0);
  }
});
test('refuses when a newer verification of the same head exists', async () => {
  const newer = { id: 60, head_branch: BRANCH, html_url: 'https://github.com/r/60' };
  const r = rig({ siblings: [{ id: 50, head_branch: BRANCH }, newer] });
  await assert.rejects(go(r), /not the latest verification/); assert.equal(r.calls.length, 0);
});
test('only trusted main code in the company repository may run it', async () => {
  for (const [context, message] of [[{ eventName: 'pull_request' }, /trusted main/], [{ ref: 'refs/heads/x' }, /trusted main/],
    [{ payload: { repository: { id: 2 } } }, /company submission repository/], [{ repo: { owner: 'x', repo: 'y' } }, /company submission repository/]]) {
    const r = rig({ context }); await assert.rejects(go(r), message); assert.equal(r.calls.length, 0);
  }
});
test('run_id must be a plain run number', async () => {
  for (const bad of ['', '0', '12abc', '5 0', '-1', '1e3', '../x']) {
    const r = rig(); await assert.rejects(go(r, { runId: bad }), /workflow run number/); assert.equal(r.calls.length, 0);
  }
});
