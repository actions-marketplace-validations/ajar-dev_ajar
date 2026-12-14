// The only part that talks to the network: it asks the Ajar server about one repository and sends the
// content script words for Triage, Write and Maintain. It reads nothing from GitHub and holds no state.
import { runCheck } from './check.js';
import { buildView } from './view.js';

async function answer(repo) {
  // A service worker is stopped after 30 s without events; asking the browser something now and then keeps it up.
  const result = await runCheck(repo, { onProgress: () => { chrome.runtime.getPlatformInfo().catch(() => {}); } });
  if (!result.ok) return { ok: false, kind: result.kind };
  try { return { ok: true, view: buildView(result.data) }; }
  catch { return { ok: false, kind: 'bad_response' }; }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type !== 'ajar:check' || typeof message.repo !== 'string') return false;
  // Only this extension's own content script, on a github.com page.
  if (sender.id !== chrome.runtime.id || !String(sender.url || '').startsWith('https://github.com/')) { sendResponse({ ok: false, kind: 'forbidden' }); return false; }
  answer(message.repo).then(sendResponse);
  return true;
});
