// The browser extension (../../../extension), checked without a browser: what its manifest asks for, that its
// copies of the site's files are the site's files, how a check is asked and answered, and the words it shows
// for each role. The page itself is in extension-page.test.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { runCheck, API_BASE, INTENT } from '../../../extension/check.js';
import { buildView, recommended, BADGE, TONE } from '../../../extension/view.js';
import '../../../extension/shared.js';
import * as story from '../js/story.js';
globalThis.__story = story;

const S = globalThis.AjarShared;
const ext = path => new URL(`../../../extension/${path}`, import.meta.url);
const site = path => new URL(`../${path}`, import.meta.url);
const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const auto = read('../mock/demo-autorelease.json'), manual = read('../mock/demo-manual-release.json');
const admin = read('./fixtures/unknowns-admin.json'), secrets = read('./fixtures/unknowns-secrets.json');
const copy = value => structuredClone(value);
const REPORTS = { auto, manual, admin, secrets };

test('the manifest asks for one host and nothing else', () => {
  const m = JSON.parse(readFileSync(ext('manifest.json'), 'utf8'));
  assert.equal(m.manifest_version, 3);
  assert.deepEqual(m.host_permissions, [`${API_BASE}/*`]);
  assert.equal(m.permissions, undefined, 'no API permission at all: no tabs, cookies, storage, scripting');
  assert.equal(m.optional_permissions, undefined); assert.equal(m.optional_host_permissions, undefined);
  assert.equal(m.web_accessible_resources, undefined);
  assert.deepEqual(m.content_scripts.length, 1);
  assert.deepEqual(m.content_scripts[0].matches, ['https://github.com/*/*/invite_member*']);
  assert.deepEqual(m.content_scripts[0].js, ['shared.js', 'content.js']);
  assert.equal(m.background.service_worker, 'background.js');
  assert.equal(readdirSync(ext('.')).filter(f => f.endsWith('.js') || f.endsWith('.css') || f === 'manifest.json').every(f => ['manifest.json', 'background.js', 'check.js', 'view.js', 'shared.js', 'content.js', 'panel.css'].includes(f)), true, 'a new file needs a look at the manifest');
});

test('the extension’s copies of the site’s files are the site’s files', () => {
  for (const f of ['analysis.js', 'story.js', 'config.js', 'poll.js']) {
    assert.equal(readFileSync(ext(`lib/${f}`), 'utf8'), readFileSync(site(`js/${f}`), 'utf8'), `extension/lib/${f} differs: cp web/site/js/${f} extension/lib/${f}`);
  }
  assert.deepEqual(readdirSync(ext('lib')).sort(), ['analysis.js', 'config.js', 'poll.js', 'story.js']);
});

test('the badge words and tones are the report’s', () => {
  const src = readFileSync(site('js/report.js'), 'utf8');
  const words = JSON.parse(src.match(/const badgeWords = (\{[^}]*\});/)[1].replace(/(\w+):/g, '"$1":').replace(/'/g, '"'));
  assert.deepEqual(BADGE, words);
  const css = readFileSync(site('css/site.css'), 'utf8');
  assert.match(css, /\.result-badge\[data-outcome=reachable\]\{background:#f8d9d2;color:#8a2a22\}/);
  assert.equal(TONE.reachable, 'red'); assert.equal(TONE.unknown, 'orange'); assert.equal(TONE.blocked, 'green');
});

test('code reads and writes nothing it should not', () => {
  for (const f of ['background.js', 'check.js', 'view.js', 'shared.js', 'content.js']) {
    const src = readFileSync(ext(f), 'utf8');
    assert.doesNotMatch(src, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|localStorage|sessionStorage|document\.cookie|chrome\.(cookies|tabs|storage|scripting)/, f);
    assert.doesNotMatch(src, /api\.github\.com/, f);
  }
  // The content script never fetches; only the worker reaches the network.
  assert.doesNotMatch(readFileSync(ext('content.js'), 'utf8'), /\bfetch\(|XMLHttpRequest|sendBeacon|WebSocket/);
  assert.doesNotMatch(readFileSync(ext('background.js'), 'utf8'), /document\./);
});

test('OWNER/REPO comes from the address, and only from an invite address', () => {
  assert.equal(S.repoFromPath('/ajar-dev/demo-watch/invite_member'), 'ajar-dev/demo-watch');
  assert.equal(S.repoFromPath('/acme-demo/my.repo_1/invite_member/'), 'acme-demo/my.repo_1');
  for (const bad of ['/ajar-dev/demo-watch', '/ajar-dev/demo-watch/members', '/a/b/c/invite_member', '/-bad/repo/invite_member', '/ajar-dev/../invite_member', '', undefined]) assert.equal(S.repoFromPath(bad), null, String(bad));
  assert.equal(S.ROLE_BY_VALUE.push, 'write'); assert.equal(S.ROLE_BY_VALUE.pull, 'read');
  assert.deepEqual(Object.keys(S.ROLE_BY_VALUE), ['pull', 'triage', 'moderate', 'push', 'maintain', 'admin']);
});

// ---- the check ------------------------------------------------------------------------------------
const reply = (status, body) => ({ status, ok: status >= 200 && status < 300, json: async () => body });
const pending = job => reply(202, { schema_version: 1, ok: true, pending: true, job, state: 'running' });
function server(script) {
  const calls = [];
  const fetch = async (url, options = {}) => { calls.push({ url: String(url), options }); const r = await script(String(url), calls); if (r instanceof Error) throw r; return r; };
  return { fetch, calls };
}
const quick = { pollMs: 1 };

test('a check starts with GET /api/check, follows the job, and sends nothing but the repository and the intent', async () => {
  const s = server((url, calls) => url.includes('/api/check?') ? pending('job-1234567890abcdef') : calls.length < 4 ? pending('job-1234567890abcdef') : reply(200, auto));
  const result = await runCheck('ajar-dev/demo-autorelease', { fetch: s.fetch, ...quick });
  assert.equal(result.ok, true); assert.equal(result.data.repository.full_name, 'ajar-dev/demo-autorelease');
  assert.equal(s.calls[0].url, `${API_BASE}/api/check?repo=ajar-dev%2Fdemo-autorelease&intent=${INTENT}`);
  assert.deepEqual(s.calls.slice(1).map(c => c.url), Array(s.calls.length - 1).fill(`${API_BASE}/api/job/job-1234567890abcdef`));
  assert.ok(s.calls.length >= 3, 'it polled');
  for (const c of s.calls) {
    assert.equal(c.options.credentials, 'omit'); assert.equal(c.options.cache, 'no-store'); assert.equal(c.options.referrerPolicy, 'no-referrer');
    assert.deepEqual(Object.keys(c.options.headers), ['Accept']); assert.equal(c.options.body, undefined); assert.equal(c.options.method, undefined);
    assert.ok(c.url.startsWith(`${API_BASE}/api/`));
  }
});
test('an answer without a job (cached) is used as it is', async () => {
  const s = server(() => reply(200, manual));
  assert.equal((await runCheck('ajar-dev/demo-manual-release', { fetch: s.fetch, ...quick })).ok, true);
  assert.equal(s.calls.length, 1);
});
test('a repository name that is not exactly OWNER/REPO is not sent at all', async () => {
  const s = server(() => reply(200, auto));
  for (const bad of ['https://github.com/ajar-dev/x', 'a/b/c', '', 'ajar-dev/demo-autorelease?x=1', 'ajar-dev/demo-autorelease.git', null, 42]) assert.deepEqual(await runCheck(bad, { fetch: s.fetch, ...quick }), { ok: false, kind: 'invalid_repository' }, String(bad));
  assert.equal(s.calls.length, 0);
});
test('every failure is a kind, never a report', async () => {
  const run = async script => (await runCheck('ajar-dev/x', { fetch: server(script).fetch, ...quick }));
  const err = (status, kind) => reply(status, { schema_version: 1, ok: false, error: { kind, message: 'x' } });
  assert.deepEqual(await run(() => err(404, 'not_found')), { ok: false, kind: 'not_found' });
  assert.deepEqual(await run(() => err(429, 'busy')), { ok: false, kind: 'busy' });
  assert.deepEqual(await run(() => err(503, 'rate_limited')), { ok: false, kind: 'rate_limited' });
  assert.deepEqual(await run(() => reply(429, { not: 'ours' })), { ok: false, kind: 'rate_limited' });
  assert.deepEqual(await run(() => reply(502, '<html>')), { ok: false, kind: 'bad_response' });
  assert.deepEqual(await run(url => url.includes('/api/check?') ? pending('job-1234567890abcdef') : err(410, 'job_lost')), { ok: false, kind: 'job_lost' });
  assert.deepEqual(await run(() => new TypeError('offline')), { ok: false, kind: 'network' });
  assert.deepEqual(await run(url => url.includes('/api/check?') ? pending('job-1234567890abcdef') : new TypeError('offline')), { ok: false, kind: 'network' });
  // 200 with ok:false is the server's own error.
  assert.deepEqual(await run(() => reply(200, { schema_version: 1, ok: false, error: { kind: 'forbidden' } })), { ok: false, kind: 'forbidden' });
  // A report in a format this code does not know is not a conclusion.
  const odd = copy(auto); odd.schema_version = 2;
  assert.deepEqual(await run(() => reply(200, odd)), { ok: false, kind: 'bad_response' });
  const noRole = copy(auto); delete noRole.roles.write;
  assert.deepEqual(await run(() => reply(200, noRole)), { ok: false, kind: 'bad_response' });
  const badStatus = copy(auto); badStatus.roles.write.capabilities[0].status = 'safe';
  assert.deepEqual(await run(() => reply(200, badStatus)), { ok: false, kind: 'bad_response' });
});
test('a check that never ends stops at the time limit', async () => {
  const s = server(() => pending('job-1234567890abcdef'));
  const result = await runCheck('ajar-dev/x', { fetch: s.fetch, pollMs: 5, signal: AbortSignal.timeout(60) });
  assert.deepEqual(result, { ok: false, kind: 'timeout' });
});
test('not public and not an organization are no check', async () => {
  const priv = copy(auto); priv.repository.visibility = 'private';
  assert.deepEqual(await runCheck('ajar-dev/x', { fetch: server(() => reply(200, priv)).fetch, ...quick }), { ok: false, kind: 'private' });
  const unknown = copy(auto); delete unknown.repository.visibility;
  assert.deepEqual(await runCheck('ajar-dev/x', { fetch: server(() => reply(200, unknown)).fetch, ...quick }), { ok: false, kind: 'private' });
  const user = copy(auto); user.repository.owner_type = 'User';
  assert.deepEqual(await runCheck('ajar-dev/x', { fetch: server(() => reply(200, user)).fetch, ...quick }), { ok: false, kind: 'personal_account' });
  const noType = copy(auto); delete noType.repository.owner_type;
  assert.deepEqual(await runCheck('ajar-dev/x', { fetch: server(() => reply(200, noType)).fetch, ...quick }), { ok: false, kind: 'personal_account' });
});

// ---- the words ------------------------------------------------------------------------------------
test('each seal comes from the report: red when a secret is reached, orange when not confirmed', () => {
  const v = buildView(auto);
  assert.deepEqual([v.roles.write.tone, v.roles.write.badge], ['red', 'Not safe yet']);
  assert.deepEqual([v.roles.maintain.tone, v.roles.maintain.badge], ['red', 'Not safe yet']);
  assert.deepEqual([v.roles.triage.tone, v.roles.triage.badge], ['green', 'No secret reached']);
  assert.equal(v.recommended, 'Recommended now: Triage');
  const m = buildView(manual);
  assert.deepEqual([m.roles.write.tone, m.roles.write.badge], ['green', 'No secret reached']);
  assert.equal(m.recommended, 'Recommended now: Write');
  const a = buildView(admin);
  for (const role of ['triage', 'write', 'maintain']) assert.deepEqual([a.roles[role].tone, a.roles[role].badge], ['orange', 'Not confirmed'], role);
  assert.deepEqual([buildView(secrets).roles.write.tone, buildView(secrets).roles.write.badge], ['orange', 'Not confirmed']);
});
test('the sentences are the report’s own, one or two of them', () => {
  const v = buildView(auto);
  assert.equal(v.roles.write.text, 'They could create a release tag. So someone with Write could publish a release with your credentials, or read that secret with a workflow of their own.');
  assert.equal(v.roles.triage.text, 'They could organize issues and pull requests, but they couldn’t push code or touch releases. Nothing dangerous was reached in this check.');
  assert.equal(buildView(admin).roles.write.text, 'We couldn’t confirm whether they could read your secrets with a workflow of their own, push code to a branch or create release tags, because some settings need an admin to read. That is treated as not safe.');
  for (const data of Object.values(REPORTS)) for (const role of ['triage', 'write', 'maintain']) {
    const n = buildView(data).roles[role].text.split(/(?<=\.)\s+/).length;
    assert.ok(n >= 1 && n <= 2, `${data.repository.full_name} ${role}: ${n} sentences`);
  }
});
test('when reads are missing the panel says how many answers are confirmed, and how to read the rest', () => {
  const w = buildView(admin).roles.write;
  assert.match(w.note, /^Confirmed from public settings: \d+ of \d+ answers for Write\. \d+ need the repository owner’s access\. Run as an admin: ajar check acme-demo\/unknowns$/);
  assert.equal(buildView(admin).roles.triage.note.endsWith('Run as an admin: ajar check acme-demo/unknowns'), true);
  assert.equal(buildView(auto).roles.write.note, '', 'a fully read repository has no note');
  const planOnly = copy(manual); planOnly.unread = [{ what: 'rulesets', status: 403, plan: true }];
  assert.doesNotMatch(buildView(planOnly).roles.write.note, /Run as an admin/, 'a plan limit is not fixed by an admin');
});
test('nothing becomes a green seal or the word "safe" when a read is missing', () => {
  for (const [name, data] of Object.entries(REPORTS)) for (const role of ['triage', 'write', 'maintain']) {
    const view = buildView(data).roles[role];
    if (data.unread.length) assert.notEqual(view.tone, 'green', `${name} ${role}`);
    assert.doesNotMatch(`${view.badge} ${view.text} ${view.note}`.replace(/\bnot safe\b/gi, ''), /\bsafe\b|\bsecure\b/i, `${name} ${role}`);
    assert.notEqual(view.badge, '');
  }
  // Edit the report: every way to lose a read turns green into not-green.
  const a = copy(manual); a.unread = [{ what: 'rulesets', status: 403 }];
  assert.notEqual(buildView(a).roles.write.tone, 'green');
  const b = copy(manual); b.roles.write.capabilities.find(c => c.id === 'run_release_automation').status = 'unknown';
  assert.equal(buildView(b).roles.write.tone, 'orange');
  const c = copy(manual); c.roles.write.available = 'unknown';
  assert.equal(buildView(c).roles.write.tone, 'orange');
  // A status this code does not know never reaches buildView: runCheck refuses the report (see 'every failure is a kind').
});
test('a role the repository cannot give is said so, not graded', () => {
  const x = copy(auto); x.roles.maintain.available = false;
  const v = buildView(x).roles.maintain;
  assert.deepEqual([v.tone, v.badge], ['gray', 'Role not available']);
  assert.equal(v.text, 'Maintain isn’t a role you can give on this repository.');
});
test('Read, Admin and Moderate are one fixed sentence, never graded and never green', () => {
  assert.equal(S.FIXED.admin.text, 'Admin can do everything, including settings and secrets.');
  assert.equal(S.FIXED.moderate.text, "Ajar doesn't model GitHub's new Moderate role yet.");
  assert.equal(S.FIXED.read.text, 'Read can see the code; Ajar doesn’t calculate it.');
  assert.doesNotMatch(S.FIXED.read.text, /like anyone/);
  for (const [role, item] of Object.entries(S.FIXED)) assert.equal(item.tone, 'gray', role);
  assert.equal(S.OTHER_ROLE.tone, 'gray');
  // The report's note for a public organization repository adds ", like anyone" to Read (story.js, gridNote); the panel
  // appears before visibility is known, so its Read sentence leaves that out. Admin is the same.
  const { gridNote } = globalThis.__story;
  assert.equal(gridNote(auto), `${S.FIXED.read.text.replace('the code;', 'the code, like anyone;')} ${S.FIXED.admin.text}`);
});
test('"Recommended now" names a role only when the report does', () => {
  const r = decision => ({ recommendation: { decision, role_now: null } });
  assert.equal(recommended(r('no_role_needed')), 'Recommended now: no role needed');
  assert.equal(recommended(r('harden_first')), 'Recommended now: no role yet');
  assert.equal(recommended(r('confirm_first')), 'Recommended now: not confirmed yet');
  assert.equal(recommended(r('no_role_confirmed')), 'Recommended now: not confirmed yet');
  assert.equal(recommended({ recommendation: { decision: 'whatever' } }), 'Recommended now: not confirmed yet');
  assert.equal(recommended({}), 'Recommended now: not confirmed yet');
  assert.equal(recommended({ recommendation: { decision: 'grant_now', role_now: 'maintain' } }), 'Recommended now: Maintain');
});
test('the words when there is no report are honest', () => {
  assert.equal(S.messageFor('network', 'acme/x'), "Ajar couldn't check this repository now. Run: ajar check acme/x");
  assert.equal(S.messageFor('anything-new', 'acme/x'), "Ajar couldn't check this repository now. Run: ajar check acme/x");
  assert.match(S.messageFor('not_found', 'acme/x'), /public repositories.*private or couldn't be found\. Nothing was concluded\. Run: ajar check acme\/x$/);
  assert.match(S.messageFor('private', 'acme/x'), /private/);
  assert.match(S.messageFor('daily_limit', 'acme/x'), /check limit.*Nothing was concluded\. Run: ajar check acme\/x$/);
  assert.match(S.messageFor('personal_account', 'acme/x'), /organization repositories only.*Nothing was concluded\.$/);
  for (const kind of ['network', 'timeout', 'job_lost', 'bad_response', 'not_found', 'private', 'personal_account', 'busy', 'rate_limited', 'internal_error', 'forbidden', 'gh_not_logged_in', undefined]) {
    assert.doesNotMatch(S.messageFor(kind, 'acme/x').replace(/\bnot safe\b/gi, ''), /\bsafe\b|\bsecure\b|no risk/i, String(kind));
  }
});
