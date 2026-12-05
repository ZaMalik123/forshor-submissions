'use strict';
// Bounded retry for GitHub API calls in the trusted CI scripts (scripts/ci/github_retry.js), and where it is wired in.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const retry = require('./ci/github_retry.js');
const notify = require('./ci/notify_submitters.js');
const admission = require('./ci/submission_admission.js');

const http = (status, extra = {}) => Object.assign(new Error(`HTTP ${status}`), { status, ...extra });
const quiet = () => { const sleeps = []; return { sleeps, sleep: async ms => { sleeps.push(ms); }, random: () => 0.5 }; };
const flaky = (errors, value = 'ok') => { const state = { calls: 0 }; state.fn = async () => { const e = errors[state.calls++]; if (e) throw e; return value; }; return state; };

test('which failures are transient: 5xx, resets, timeouts, rate limits; never a real answer', () => {
  for (const e of [http(500), http(502), http(503), http(504), http(408), http(429),
    http(403, { message: 'You have exceeded a secondary rate limit' }), http(403, { response: { headers: { 'retry-after': '5' } } }),
    http(403, { response: { headers: { 'x-ratelimit-remaining': '0' } } }),
    Object.assign(new Error('read ECONNRESET'), { code: 'ECONNRESET' }), Object.assign(new Error('x'), { cause: { code: 'UND_ERR_SOCKET' } }),
    Object.assign(new Error('fetch failed'), {}), new Error('other side closed')])
    assert.equal(retry.isTransient(e), true, String(e.message));
  for (const e of [http(400), http(401), http(403, { message: 'Resource not accessible by integration' }), http(404), http(409), http(422), http(501), http(200),
    new Error('Expected exactly one main pull request'), null, undefined, 'text'])
    assert.equal(retry.isTransient(e), false, String(e?.message ?? e));
});

test('a transient failure is retried with exponential backoff and then succeeds', async () => {
  const r = quiet(), f = flaky([http(503), http(502)]);
  assert.equal(await retry.withRetry(f.fn, { ...r }), 'ok');
  assert.equal(f.calls, 3);
  assert.deepEqual(r.sleeps, [1000, 2000]);
});

test('the number of attempts is capped and the original error comes back unchanged', async () => {
  const r = quiet(), error = http(503), f = flaky([error, error, error, error, error, error]);
  await assert.rejects(retry.withRetry(f.fn, { ...r }), e => e === error && e.status === 503 && e.retriesExhausted === true);
  assert.equal(f.calls, 4);
  assert.deepEqual(r.sleeps, [1000, 2000, 4000]);
});

test('the total sleeping time is capped', async () => {
  const r = quiet(), f = flaky(Array.from({ length: 20 }, () => http(500)));
  await assert.rejects(retry.withRetry(f.fn, { ...r, attempts: 20, baseMs: 10000, maxDelayMs: 100000, budgetMs: 50000 }));
  assert.equal(f.calls, 3); // sleeps of 10 s and 20 s fit in 50 s; the next, 40 s, would not
});

test('a real answer is never retried', async () => {
  for (const status of [400, 401, 403, 404, 409, 422]) {
    const r = quiet(), f = flaky([http(status, { message: 'Forbidden' }), null]);
    await assert.rejects(retry.withRetry(f.fn, { ...r }), e => e.status === status);
    assert.equal(f.calls, 1, `status ${status}`);
    assert.deepEqual(r.sleeps, []);
  }
});

test('Retry-After is honoured when short and ends the retrying at once when longer than the per-delay cap', async () => {
  const short = quiet(), a = flaky([http(403, { response: { headers: { 'retry-after': '3' } } })]);
  assert.equal(await retry.withRetry(a.fn, { ...short }), 'ok');
  assert.deepEqual(short.sleeps, [3000]);
  const long = quiet(), b = flaky([http(429, { response: { headers: { 'retry-after': '3600' } } }), null]);
  await assert.rejects(retry.withRetry(b.fn, { ...long }), e => e.status === 429);
  assert.equal(b.calls, 1); assert.deepEqual(long.sleeps, []);
  const primary = quiet(), now = 1_000_000, reset = String(Math.ceil((now + 5000) / 1000));
  const c = flaky([http(403, { response: { headers: { 'x-ratelimit-remaining': '0', 'x-ratelimit-reset': reset } } })]);
  assert.equal(await retry.withRetry(c.fn, { ...primary, now: () => now }), 'ok');
  assert.ok(primary.sleeps[0] > 4000 && primary.sleeps[0] <= 7000, String(primary.sleeps));
});

test('an ambiguous failure of a non-idempotent call is not retried; a rate limit (request not processed) is', async () => {
  const r = quiet(), f = flaky([http(503), null]);
  await assert.rejects(retry.withRetry(f.fn, { ...r, safe: false }), e => e.status === 503 && e.retriesExhausted !== true);
  assert.equal(f.calls, 1);
  const g = flaky([http(403, { message: 'secondary rate limit' })]);
  assert.equal(await retry.withRetry(g.fn, { ...r, safe: false }), 'ok');
  assert.equal(g.calls, 2);
});

function fakeGithub(log, failures = {}) {
  const fn = (name, value) => async (params) => {
    log.push(name);
    const e = (failures[name] || []).shift();
    if (e) throw e;
    return value ?? { data: { name } };
  };
  const github = { rest: {
    actions: { getWorkflowRun: fn('getWorkflowRun') },
    issues: { listComments: fn('listComments', { data: [] }), createComment: fn('createComment'), updateComment: fn('updateComment') },
    pulls: { update: fn('pulls.update'), get: fn('pulls.get') },
    checks: { update: fn('checks.update'), create: fn('checks.create'), get: fn('checks.get') },
    git: { createRef: fn('createRef') },
  }, paginate: async (route, params) => { log.push('paginate'); const e = (failures.paginate || []).shift(); if (e) throw e; return (await route(params)).data; } };
  github.rest.issues.listComments.endpoint = { marker: true };
  return github;
}

test('the wrapped client retries reads, pagination and idempotent writes, and passes the route through unwrapped', async () => {
  const log = [], r = quiet();
  const raw = fakeGithub(log, { getWorkflowRun: [http(503), Object.assign(new Error('x'), { code: 'ECONNRESET' })], 'checks.update': [http(502)], 'pulls.update': [http(504)],
    paginate: [http(500)] });
  const github = retry.retrying(raw, null, r);
  assert.equal((await github.rest.actions.getWorkflowRun({})).data.name, 'getWorkflowRun');
  await github.rest.checks.update({}); await github.rest.pulls.update({});
  assert.deepEqual(await github.paginate(github.rest.issues.listComments, {}), []);
  assert.equal(log.filter(x => x === 'getWorkflowRun').length, 3);
  assert.equal(log.filter(x => x === 'checks.update').length, 2);
  assert.equal(log.filter(x => x === 'pulls.update').length, 2);
  assert.equal(log.filter(x => x === 'paginate').length, 2);
  assert.equal(github.rest.issues.listComments.endpoint.marker, true, 'method properties (octokit `endpoint`) are kept');
  assert.equal(retry.retrying(github), github, 'wrapping twice does not multiply the attempts');
  assert.equal(github.rest.nothing, undefined);
});

test('the wrapped client does not repeat a create or git write after a 5xx, but does after a rate limit', async () => {
  const log = [], r = quiet();
  const raw = fakeGithub(log, { createComment: [http(503)], 'checks.create': [http(502)], createRef: [http(500)] });
  const github = retry.retrying(raw, null, r);
  for (const call of [() => github.rest.issues.createComment({}), () => github.rest.checks.create({}), () => github.rest.git.createRef({})])
    await assert.rejects(call(), e => e.status >= 500);
  assert.deepEqual(log, ['createComment', 'checks.create', 'createRef']);
  const limited = fakeGithub([], { createComment: [http(403, { message: 'secondary rate limit' })] });
  await retry.retrying(limited, null, r).rest.issues.createComment({});
  assert.deepEqual(r.sleeps, [1000]);
});

test('every retry is logged', async () => {
  const lines = [], core = { info: m => lines.push(m) };
  const github = retry.retrying(fakeGithub([], { getWorkflowRun: [http(503)] }), core, quiet());
  await github.rest.actions.getWorkflowRun({});
  assert.equal(lines.length, 1); assert.match(lines[0], /actions\.getWorkflowRun: 503; retry 1 of 3/);
});

test('upsert: a create that succeeded but answered 503 is found by its marker on the repeat, never duplicated', async () => {
  const comments = [], r = quiet();
  let first = true;
  const github = retry.retrying({ rest: { issues: {
    listComments: async () => ({ data: comments }),
    createComment: async ({ body }) => { comments.push({ id: comments.length + 1, body, user: { login: 'github-actions[bot]' } }); if (first) { first = false; throw http(503); } return {}; },
    updateComment: async ({ comment_id, body }) => { comments.find(c => c.id === comment_id).body = body; return {}; },
  } }, paginate: async (route, params) => (await route(params)).data }, null, r);
  const orig = retry.defaults.sleep; retry.defaults.sleep = r.sleep;
  try {
    const marker = '<!-- forshor-status:x -->';
    await notify.upsert({ github, context: { repo: { owner: 'o', repo: 'r' } }, prNumber: 1, marker, body: `${marker}\nhello` });
    assert.equal(comments.length, 1);
    assert.equal(comments[0].body, `${marker}\nhello`);
  } finally { retry.defaults.sleep = orig; }
});

test('upsert: a persistent read failure costs the attempt cap, not its square', async () => {
  const log = [], r = quiet();
  const github = retry.retrying({ rest: { issues: { listComments: async () => { log.push('list'); throw http(503); } } },
    paginate: async (route, params) => (await route(params)).data }, null, r);
  const orig = retry.defaults.sleep; retry.defaults.sleep = r.sleep;
  try {
    await assert.rejects(notify.upsert({ github, context: { repo: { owner: 'o', repo: 'r' } }, prNumber: 1, marker: 'm', body: 'm' }), e => e.status === 503);
    assert.equal(log.length, 4);
  } finally { retry.defaults.sleep = orig; }
});

test('admission wait survives a 503 on the history read, then reports the approval', async () => {
  const REPO_ID = admission.REPOSITORY_ID, at = Date.now();
  const actor = { id: 7, login: 'p' };
  const source = { actor, triggering_actor: actor, run_started_at: new Date(at).toISOString() };
  const approval = { id: 5, workflow_id: 200, path: admission.ADMISSION, event: 'workflow_run', head_branch: 'main', actor, repository: { id: REPO_ID },
    display_title: 'admission:10:1', created_at: new Date(at).toISOString(), status: 'completed', conclusion: 'success', html_url: 'https://github.com/x/5' };
  let lists = 0;
  const github = { rest: { actions: {
    getWorkflow: async () => ({ data: { id: 200 } }),
    getWorkflowRun: async () => ({ data: source }),
    listWorkflowRuns: async () => { if (lists++ === 0) throw http(503); return { data: { total_count: 1, workflow_runs: [approval] } }; },
  } } };
  const notices = [], core = { notice: m => notices.push(m), summary: { addHeading() { return this; }, addRaw() { return this; }, async write() {} } };
  const context = { repo: { owner: 'zapatacomputing', repo: 'forshor-submissions' }, payload: { repository: { id: REPO_ID } }, eventName: 'pull_request', runId: 10 };
  const orig = retry.defaults.sleep; retry.defaults.sleep = async () => {};
  try { await admission.wait({ github, context, core, attempt: 1, sleep: async () => {} }); } finally { retry.defaults.sleep = orig; }
  assert.equal(lists, 2); assert.match(notices[0], /quota approved/);
});

test('restart and the publisher check creation are wired through the retrying client', async () => {
  const orig = retry.defaults.sleep; retry.defaults.sleep = async () => {};
  const root = process.cwd(), dir = fs.mkdtempSync(path.join(os.tmpdir(), 'forshor-wired-'));
  try {
    let reads = 0;
    const context = { repo: { owner: 'zapatacomputing', repo: 'forshor-submissions' }, payload: { repository: { id: admission.REPOSITORY_ID } }, eventName: 'workflow_dispatch', ref: 'refs/heads/main' };
    const run = { repository: { id: admission.REPOSITORY_ID }, path: admission.VERIFY, event: 'pull_request', status: 'completed', conclusion: 'success' };
    const github = { rest: { actions: { getWorkflowRun: async () => { if (reads++ === 0) throw http(503); return { data: run }; } } } };
    await assert.rejects(require('./ci/restart_submission.js').restart({ github, context, core: {}, runId: '50', inputs: ['x'] }), /only a completed failed or cancelled run/);
    assert.equal(reads, 2);

    process.chdir(dir);
    let lists = 0, created = 0;
    const gh = { paginate: async () => { if (lists++ === 0) throw http(502); return []; },
      rest: { checks: { listForRef: async () => ({}), create: async () => { created++; return { data: { id: 7 } }; } } } };
    const state = await require('./ci/pr_publication.js').begin({ github: gh, context: { repo: context.repo, runId: 9 }, run: { id: 1, run_attempt: 1 }, pr: { number: 3, headSha: 'a'.repeat(40) } });
    assert.equal(state.checkId, 7); assert.equal(lists, 2); assert.equal(created, 1);
  } finally { process.chdir(root); retry.defaults.sleep = orig; fs.rmSync(dir, { recursive: true, force: true }); }
});

test('a frozen verify workflow that checks out only submission_admission.js still loads it (no retry helper on disk)', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'forshor-frozen-'));
  try {
    fs.copyFileSync(path.join(__dirname, 'ci/submission_admission.js'), path.join(dir, 'submission_admission.js'));
    const out = execFileSync(process.execPath, ['-e', "const m=require(process.argv[1]); console.log(typeof m.wait, typeof m.admit)", path.join(dir, 'submission_admission.js')], { encoding: 'utf8' });
    assert.equal(out.trim(), 'function function');
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

const ROOT = path.join(__dirname, '..');
test('every workflow that sparse-checks-out a script that needs the retry helper also checks out the helper', () => {
  const dir = path.join(ROOT, '.github/workflows');
  let checked = 0;
  for (const file of fs.readdirSync(dir).filter(f => f.endsWith('.yml'))) {
    const text = fs.readFileSync(path.join(dir, file), 'utf8');
    for (const block of text.matchAll(/sparse-checkout: \|?\n?((?:\s+scripts\/[^\n]*\n?)+|[^\n]*scripts\/ci\/[^\n]*)/g)) {
      const listed = block[1].split('\n').map(s => s.trim()).filter(Boolean);
      const needs = listed.filter(p => ['scripts/ci/submission_admission.js', 'scripts/ci/restart_submission.js'].includes(p));
      if (needs.length) { checked++; assert.ok(listed.includes('scripts/ci/github_retry.js'), `${file} sparse-checks-out ${needs} without github_retry.js`); }
    }
  }
  assert.equal(checked, 3, 'admission, restart and the verify workflow wait step');
});

test('the retry helper is not a verification input: adding it cannot change the verification identity', () => {
  const inputs = JSON.parse(execFileSync('python3', [path.join(__dirname, 'ci/verification_identity.py'), '--inputs'], { encoding: 'utf8', cwd: ROOT }));
  const file = 'scripts/ci/github_retry.js';
  assert.ok(!inputs.some(i => file === i || file.startsWith(`${i}/`)), 'github_retry.js must stay outside verification_identity.py INPUTS');
});
