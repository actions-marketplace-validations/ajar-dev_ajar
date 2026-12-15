// One check of one repository, the way the site does it (web/site/js/app.js, fetchCheck): GET /api/check
// answers 202 with a job id; GET /api/job/<id> every pollMs until the final answer (js/poll.js, unchanged).
// Returns { ok: true, data } or { ok: false, kind }. Never throws, and never turns a failure into a report.
import { followJob, JobError } from './lib/poll.js';
import { config } from './lib/config.js';
import { validateResult, parseRepo } from './lib/analysis.js';

export const API_BASE = 'https://ajar-b57eed4.deployxa.online';
export const INTENT = 'prepare-release'; // the site's default

export async function runCheck(repo, { fetch = globalThis.fetch.bind(globalThis), base = API_BASE, signal = AbortSignal.timeout(config.timeoutMs), pollMs = config.pollMs, onProgress = () => {} } = {}) {
  let parsed;
  try { parsed = parseRepo(repo); } catch { return { ok: false, kind: 'invalid_repository' }; }
  if (parsed !== repo) return { ok: false, kind: 'invalid_repository' };
  // No cookies, no cache: the only thing in the request is the repository name.
  const send = (url, options = {}) => fetch(url, { ...options, credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer' });
  let response;
  try { response = await send(`${base}/api/check?${new URLSearchParams({ repo, intent: INTENT })}`, { signal, headers: { Accept: 'application/json' } }); }
  catch { return { ok: false, kind: signal.aborted ? 'timeout' : 'network' }; }
  if (response.status === 202) {
    try { response = await followJob(response, { base, fetch: send, signal, pollMs, maxFailures: config.pollFailures, onProgress }); }
    catch (error) { return { ok: false, kind: error instanceof JobError ? error.kind : signal.aborted ? 'timeout' : 'network' }; }
  }
  let body;
  try { body = await response.json(); } catch { return { ok: false, kind: response.status === 429 ? 'rate_limited' : 'bad_response' }; }
  if (!response.ok) return { ok: false, kind: typeof body?.error?.kind === 'string' ? body.error.kind : response.status === 429 ? 'rate_limited' : 'bad_response' };
  let data;
  try { data = validateResult(body); } catch { return { ok: false, kind: 'bad_response' }; }
  if (!data.ok) return { ok: false, kind: typeof data.error?.kind === 'string' ? data.error.kind : 'internal_error' };
  // The invite screen of a personal account is another flow, and the server answers public repositories only.
  if (data.repository.visibility !== 'public') return { ok: false, kind: 'private' };
  if (data.repository.owner_type !== 'Organization') return { ok: false, kind: 'personal_account' };
  return { ok: true, data };
}
