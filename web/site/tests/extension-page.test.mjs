// The extension's content script on a copy of GitHub's invite screen (tests/fixtures/invite-member.html), in a
// headless Chromium (tests/browser-harness.mjs). The worker is replaced by a stand-in that records the message and
// answers when the test says so. Skipped, with the reason, when there is no Chromium.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { openBrowser } from './browser-harness.mjs';
import { buildView } from '../../../extension/view.js';

const ext = f => readFileSync(new URL(`../../../extension/${f}`, import.meta.url), 'utf8');
const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const auto = read('../mock/demo-autorelease.json'), admin = read('./fixtures/unknowns-admin.json');
const FIXTURE = 'tests/fixtures/invite-member.html';
const INVITE = '/acme-demo/widgets/invite_member?invitee_type=user&invitee_id=12345';

let browser = null, reason = '';
try { browser = await openBrowser(); if (!browser) reason = 'no Chromium found (set AJAR_CHROME)'; }
catch (error) { reason = error.message; }
test.after(() => browser?.close());
const skip = browser ? false : `page checks skipped: ${reason}`;

// Opens the fixture at an address, installs the stand-in for chrome.runtime, the panel's CSS and the two scripts.
async function open({ path = INVITE, before = '' } = {}) {
  const page = await browser.page(900, 900, FIXTURE);
  await page.evaluate(`(() => {
    history.pushState({}, '', ${JSON.stringify(path)});
    window.__calls = []; window.__answer = null;
    window.chrome = { runtime: { sendMessage: message => { __calls.push(message); return new Promise((resolve, reject) => { window.__answer = { resolve, reject }; }); } } };
    const style = document.createElement('style'); style.textContent = ${JSON.stringify(ext('panel.css'))}; document.head.append(style);
    ${before}
  })()`);
  await page.evaluate(ext('shared.js'));
  await page.evaluate(ext('content.js'));
  const api = {
    ...page,
    pick: value => page.evaluate(`document.querySelector('input[name=role][value=${value}]').click()`),
    answer: value => page.evaluate(`__answer.resolve(${JSON.stringify(value)})`).then(() => page.evaluate('new Promise(r => setTimeout(r, 20))')),
    fail: () => page.evaluate('__answer.reject(new Error("Extension context invalidated."))').then(() => page.evaluate('new Promise(r => setTimeout(r, 20))')),
    calls: () => page.evaluate('__calls'),
    panels: () => page.evaluate('document.querySelectorAll("[data-ajar-panel]").length'),
    panel: () => page.evaluate(`(() => {
      const p = document.querySelector('[data-ajar-panel]'); if (!p) return null;
      const shown = sel => { const n = p.querySelector(sel); return n.hidden ? '' : n.textContent; };
      const form = document.querySelector('form'), actions = form.querySelector('.form-actions');
      return { tone: p.dataset.tone, badge: p.querySelector('.ajar-badge').textContent, title: p.querySelector('.ajar-title').textContent,
        text: shown('.ajar-text'), note: shown('.ajar-note'), rec: shown('.ajar-rec'), foot: p.querySelector('.ajar-foot').textContent,
        href: p.querySelector('a').href, rel: p.querySelector('a').rel, target: p.querySelector('a').target,
        insideForm: form.contains(p), beforeButtons: p.nextElementSibling === actions, images: p.querySelectorAll('img,script,iframe').length, display: getComputedStyle(p).display };
    })()`),
  };
  return api;
}
const ok = view => ({ ok: true, view });

test('nothing is shown or asked of the server before anyone picks a role, except the one check', { skip }, async () => {
  const page = await open();
  assert.deepEqual(await page.calls(), [{ type: 'ajar:check', repo: 'acme-demo/widgets' }]);
  assert.equal(await page.panels(), 0);
  await page.close();
});
test('picking Write shows the panel above the buttons, then the answer; other roles reuse it', { skip }, async () => {
  const page = await open();
  await page.pick('push');
  let p = await page.panel();
  assert.deepEqual([p.tone, p.badge, p.title, p.insideForm, p.beforeButtons], ['gray', 'Checking', 'Ajar · what Write could do in acme-demo/widgets', true, true]);
  assert.match(p.text, /^Checking acme-demo\/widgets\./);
  const view = buildView(auto);
  await page.answer(ok(view));
  p = await page.panel();
  assert.deepEqual([p.tone, p.badge, p.text, p.rec], ['red', 'Not safe yet', view.roles.write.text, 'Recommended now: Triage']);
  assert.equal(p.note, '');
  assert.equal(p.href, 'https://ajar-b57eed4.deployxa.online/'); assert.equal(p.rel, 'noopener noreferrer'); assert.equal(p.target, '_blank');
  assert.match(p.foot, /Full report · Read-only\. Only the repository name is sent to Ajar\.$/);
  await page.pick('triage');
  p = await page.panel();
  assert.deepEqual([p.tone, p.badge, p.title, p.text], ['green', 'No secret reached', 'Ajar · what Triage could do in acme-demo/widgets', view.roles.triage.text]);
  await page.pick('maintain');
  assert.deepEqual([(await page.panel()).tone, (await page.panel()).badge], ['red', 'Not safe yet']);
  assert.equal((await page.calls()).length, 1, 'one check per page, however many roles are tried');
  assert.equal(await page.panels(), 1);
  assert.equal((await page.panel()).display, 'block');
  if (process.env.AJAR_SHOT) writeFileSync(process.env.AJAR_SHOT, await page.screenshot());
  await page.close();
});
test('Read, Admin and Moderate show their fixed sentence at once, gray, and never wait for the check', { skip }, async () => {
  const page = await open();
  const want = { pull: ['Not calculated', 'Read can see the code, like anyone; Ajar doesn’t calculate it.'], moderate: ['Not modeled', "Ajar doesn't model GitHub's new Moderate role yet."], admin: ['Not calculated', 'Admin can do everything, including settings and secrets.'] };
  for (const [value, [badge, text]] of Object.entries(want)) {
    await page.pick(value);
    const p = await page.panel();
    assert.deepEqual([p.tone, p.badge, p.text, p.rec], ['gray', badge, text, ''], value);
  }
  await page.answer(ok(buildView(auto)));
  await page.pick('moderate');
  assert.deepEqual([(await page.panel()).tone, (await page.panel()).rec], ['gray', 'Recommended now: Triage']);
  await page.close();
});
test('a report with missing reads is orange and says how many answers are confirmed', { skip }, async () => {
  const page = await open();
  await page.pick('push'); await page.answer(ok(buildView(admin)));
  const p = await page.panel();
  assert.deepEqual([p.tone, p.badge], ['orange', 'Not confirmed']);
  assert.match(p.text, /treated as not safe\.$/);
  assert.match(p.note, /^Confirmed from public settings: .* Run as an admin: ajar check acme-demo\/unknowns$/);
  await page.close();
});
test('errors, limits, private repositories and a lost worker say so and never safe', { skip }, async () => {
  for (const [kind, pattern] of [['network', /^Ajar couldn't check this repository now\. Run: ajar check acme-demo\/widgets$/], ['not_found', /private or couldn't be found\. Nothing was concluded\. Run: ajar check acme-demo\/widgets$/],
    ['daily_limit', /check limit/], ['job_lost', /^Ajar couldn't check/], ['personal_account', /organization repositories only/]]) {
    const page = await open();
    await page.pick('maintain'); await page.answer({ ok: false, kind });
    const p = await page.panel();
    assert.deepEqual([p.tone, p.badge, p.rec], ['orange', 'Not confirmed', ''], kind);
    assert.match(p.text, pattern, kind);
    await page.pick('admin');
    assert.equal((await page.panel()).text, 'Admin can do everything, including settings and secrets.', 'a fixed role is still itself');
    await page.close();
  }
  const lost = await open();
  await lost.pick('push'); await lost.fail();
  assert.match((await lost.panel()).text, /^Ajar couldn't check this repository now\./);
  await lost.close();
  const odd = await open();
  await odd.pick('push'); await odd.answer('garbage');
  assert.deepEqual([(await odd.panel()).tone, (await odd.panel()).badge], ['orange', 'Not confirmed']);
  await odd.close();
  const empty = await open();
  await empty.pick('push'); await empty.answer(ok({ recommended: 'x', roles: {} }));
  assert.deepEqual([(await empty.panel()).tone, (await empty.panel()).badge], ['orange', 'Not confirmed']);
  await empty.close();
});
test('words from the server are text, never markup', { skip }, async () => {
  const page = await open();
  const view = buildView(auto);
  view.roles.write.text = '<img src=x onerror="document.title=\'pwned\'"><script>document.title="pwned"</script>';
  view.roles.write.note = '<b>bold</b>'; view.recommended = '<i>Recommended</i>';
  await page.pick('push'); await page.answer(ok(view));
  const p = await page.panel();
  assert.equal(p.images, 0); assert.equal(p.text, view.roles.write.text); assert.equal(p.note, '<b>bold</b>'); assert.equal(p.rec, '<i>Recommended</i>');
  assert.equal(await page.evaluate('document.title'), 'Invite a collaborator to acme-demo/widgets');
  assert.equal(await page.evaluate('document.querySelectorAll("[data-ajar-panel] b, [data-ajar-panel] i").length'), 0);
  await page.close();
});
test('a role already selected when the page loads gets its panel, and a removed panel comes back', { skip }, async () => {
  const page = await open({ before: `document.querySelector('input[value=maintain]').checked = true;` });
  assert.equal((await page.panel()).badge, 'Checking');
  assert.equal((await page.calls()).length, 1);
  await page.evaluate('document.querySelector("[data-ajar-panel]").remove()');
  await page.pick('triage');
  assert.equal(await page.panels(), 1);
  await page.close();
});
test('an address that is not an invite does nothing, and neither does a page with no roles', { skip }, async () => {
  const other = await open({ path: '/acme-demo/widgets/settings/access' });
  await other.pick('push');
  assert.deepEqual(await other.calls(), []); assert.equal(await other.panels(), 0);
  await other.close();
  const bare = await open({ before: `document.querySelectorAll('input[name=role]').forEach(r => r.remove());` });
  assert.deepEqual(await bare.calls(), []);
  await bare.close();
});
