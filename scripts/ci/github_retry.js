'use strict';

// Trusted-main code only. Bounded retry for the GitHub API calls the CI scripts make (actions/github-script runs them with `retries: 0`).
//
// Assumptions: a failed call is an Error with `status` (octokit RequestError; octokit reports a failed fetch as status 500 with the cause on `error.cause`)
// or a Node network code. A retry must never turn into a second effect, so a method is retried on an AMBIGUOUS failure (5xx, reset, timeout: the server may
// have acted) only if repeating it is harmless: reads, and the three idempotent writes listed in SAFE_WRITES. Every other write (create*, reRunWorkflow, git.*)
// is retried only when GitHub says it did not process the request (a rate limit). Idempotent compound operations (list, then create-if-absent by marker)
// are retried as a whole with `withRetry` by their owner (notify_submitters.js `upsert`).
//
// Bounds: 4 attempts, delays 1 s, 2 s, 4 s (jittered, each at most 20 s), 60 s of sleeping in total. A Retry-After (or primary-limit reset) longer than the
// per-delay cap is not waited for: the original error is thrown at once. A real answer (400, 401, 404, 409, 422, a 403 that is not a rate limit) is never retried.

const RAW = Symbol('forshor.rawGithub');
const WRAPPED = Symbol('forshor.retryingGithub');

const defaults = {
  attempts: 4,
  baseMs: 1000,
  maxDelayMs: 20000,
  budgetMs: 60000,
  sleep: ms => new Promise(resolve => setTimeout(resolve, ms)),
  random: Math.random,
  now: Date.now,
};

// Writes that give the same result when repeated after an unknown outcome.
const SAFE_WRITES = new Set(['issues.updateComment', 'pulls.update', 'checks.update']);
const READ = /^(get|list)/;
const NETWORK_CODES = new Set(['ECONNRESET', 'ETIMEDOUT', 'ECONNABORTED', 'EPIPE', 'EAI_AGAIN', 'ENOTFOUND', 'ECONNREFUSED',
  'UND_ERR_SOCKET', 'UND_ERR_CONNECT_TIMEOUT', 'UND_ERR_HEADERS_TIMEOUT']);
const NETWORK_TEXT = /ECONNRESET|ETIMEDOUT|socket hang up|fetch failed|other side closed|network error/i;

const statusOf = error => error?.status ?? error?.response?.status;
const header = (error, name) => error?.response?.headers?.[name];

function isRateLimit(error) {
  const status = statusOf(error);
  if (status === 429) return true;
  if (status !== 403) return false;
  return header(error, 'retry-after') !== undefined || header(error, 'x-ratelimit-remaining') === '0'
    || /secondary rate limit|abuse detection|rate limit exceeded/i.test(String(error?.message ?? ''));
}

/** A failure that may go away on its own (a rate limit, a 5xx, a reset or timeout), as opposed to a real answer from the API. */
function isTransient(error) {
  if (!error || typeof error !== 'object') return false;
  if (isRateLimit(error)) return true;
  const status = statusOf(error);
  if ([408, 500, 502, 503, 504].includes(status)) return true;
  if (status !== undefined && status !== null) return false;
  return NETWORK_CODES.has(error.code) || NETWORK_CODES.has(error.cause?.code) || NETWORK_TEXT.test(String(error.message ?? ''));
}

/** Milliseconds GitHub asked us to wait (Retry-After seconds, or a primary-limit reset time), or null. */
function hintOf(error, now) {
  const after = Number(header(error, 'retry-after'));
  if (Number.isFinite(after) && after >= 0) return after * 1000;
  if (header(error, 'x-ratelimit-remaining') === '0') {
    const reset = Number(header(error, 'x-ratelimit-reset'));
    if (Number.isFinite(reset)) return Math.max(0, reset * 1000 - now + 1000);
  }
  return null;
}

/**
 * Run `fn`, retrying a transient failure with exponential backoff and jitter. `safe` says whether an AMBIGUOUS failure may be retried (see top).
 * The last error is rethrown unchanged (callers keep reading `.status`), marked `retriesExhausted` once retrying was tried or ruled out for a transient
 * failure so that an outer `withRetry` does not multiply the attempts.
 */
async function withRetry(fn, { safe = true, label = 'GitHub call', log = null, ...override } = {}) {
  const cfg = { ...defaults, ...override };
  let slept = 0;
  for (let attempt = 1; ; attempt++) {
    try {
      return await fn();
    } catch (error) {
      const transient = isTransient(error) && (safe || isRateLimit(error));
      if (!transient || error.retriesExhausted === true) throw error;
      const hint = hintOf(error, cfg.now());
      const planned = hint ?? cfg.baseMs * 2 ** (attempt - 1) * (0.75 + 0.5 * cfg.random());
      if (attempt >= cfg.attempts || planned > cfg.maxDelayMs || slept + planned > cfg.budgetMs) {
        try { error.retriesExhausted = true; } catch { /* a frozen error object: rethrown as is */ }
        throw error;
      }
      slept += planned;
      log?.(`${label}: ${statusOf(error) ?? error.code ?? 'network error'}; retry ${attempt} of ${cfg.attempts - 1} in ${Math.round(planned)} ms`);
      await cfg.sleep(planned);
    }
  }
}

const isSafe = (namespace, name) => READ.test(name) || SAFE_WRITES.has(`${namespace}.${name}`);
const raw = value => (typeof value === 'function' && value[RAW]) || value;

/**
 * `github` with every `rest.<namespace>.<method>` call and `paginate` retried as above. Wrapping is lazy (methods are read at call time) and idempotent
 * (a wrapped client is returned as is). `core` is optional and only used to log each retry.
 */
function retrying(github, core = null, override = {}) {
  if (!github || github[WRAPPED]) return github;
  const log = core?.info ? message => core.info(message) : null;
  const opts = { ...override, log };
  const wrap = (fn, owner, label, safe) => {
    const wrapped = (...args) => withRetry(() => fn.apply(owner, args), { ...opts, safe, label });
    wrapped[RAW] = fn;
    return Object.assign(wrapped, fn);
  };
  const namespace = (target, space) => new Proxy(target, {
    get(t, name) {
      const value = t[name];
      return typeof value === 'function' && typeof name === 'string' ? wrap(value, t, `${space}.${name}`, isSafe(space, name)) : value;
    },
  });
  const rest = target => new Proxy(target, {
    get(t, space) {
      const value = t[space];
      return value && typeof value === 'object' && typeof space === 'string' ? namespace(value, space) : value;
    },
  });
  return new Proxy(github, {
    get(t, name) {
      if (name === WRAPPED) return true;
      if (name === RAW) return t;
      if (name === 'rest' && t.rest) return rest(t.rest);
      if (name === 'paginate' && typeof t.paginate === 'function') {
        // The whole listing is a read: start it again from page 1 rather than resume. The route is handed over unwrapped (octokit reads `.endpoint` from it).
        const paginate = (route, params) => withRetry(() => t.paginate(raw(route), params), { ...opts, safe: true, label: 'paginate' });
        return Object.assign(paginate, t.paginate);
      }
      return t[name];
    },
  });
}

module.exports = { retrying, withRetry, isTransient, isRateLimit, hintOf, defaults, SAFE_WRITES };
