// Runs only on https://github.com/OWNER/REPO/invite_member. Reads two things from the page: the repository
// in the address and the role of the radio that is selected. It asks the extension's service worker for
// one check of that repository (the worker is the only part that reaches the network), then writes a
// small panel above the form's buttons. Every word from the server goes in with textContent.
(() => {
  const S = globalThis.AjarShared;
  const repo = S.repoFromPath(location.pathname);
  if (!repo) return;
  const RADIO = 'input[type="radio"][name="role"]';
  const WAIT_MS = 200000; // the worker gives up at 180 s
  let request = null, answer = null, panel = null, role = null;

  const ask = () => {
    const timeout = new Promise(resolve => setTimeout(() => resolve({ ok: false, kind: 'timeout' }), WAIT_MS));
    const call = chrome.runtime.sendMessage({ type: 'ajar:check', repo })
      .then(reply => (reply && typeof reply === 'object' ? reply : { ok: false, kind: 'network' }), () => ({ ok: false, kind: 'network' }));
    return Promise.race([call, timeout]);
  };
  // One check per page: choosing another role reuses the answer.
  const check = () => {
    if (!request) request = ask().then(reply => { answer = reply; if (role) render(); });
    return request;
  };

  function content() {
    const label = S.ROLE_LABEL[role] || 'This role';
    const base = { title: `Ajar · what ${label} could do in ${repo}`, note: '', recommended: '' };
    if (S.FIXED[role]) return { ...base, ...S.FIXED[role], recommended: answer?.ok ? answer.view.recommended : '' };
    if (!S.COMPUTED.includes(role)) return { ...base, ...S.OTHER_ROLE };
    if (!answer) return { ...base, tone: 'gray', badge: 'Checking', text: `Checking ${repo}. A large repository can take up to a minute.` };
    if (!answer.ok) return { ...base, tone: 'orange', badge: 'Not confirmed', text: S.messageFor(answer.kind, repo) };
    const view = answer.view.roles[role];
    if (!view) return { ...base, tone: 'orange', badge: 'Not confirmed', text: S.messageFor('bad_response', repo) };
    return { ...base, ...view, recommended: answer.view.recommended };
  }

  const part = (tag, className, text) => { const node = document.createElement(tag); node.className = className; if (text !== undefined) node.textContent = text; return node; };
  function build() {
    const node = part('div', 'ajar-panel');
    node.setAttribute('role', 'status'); node.setAttribute('aria-live', 'polite'); node.dataset.ajarPanel = '';
    const head = part('div', 'ajar-head');
    head.append(part('span', 'ajar-badge'), part('span', 'ajar-title'));
    const foot = part('p', 'ajar-foot');
    const link = part('a', 'ajar-link', 'Full report');
    link.href = S.REPORT_URL; link.target = '_blank'; link.rel = 'noopener noreferrer';
    foot.append(link, part('span', 'ajar-sent', ' · Read-only. Only the repository name is sent to Ajar.'));
    node.append(head, part('p', 'ajar-text'), part('p', 'ajar-note'), part('p', 'ajar-rec'), foot);
    return node;
  }
  // Above the buttons: before the last thing in the form that holds the submit button and none of the radios.
  function place(node, radio) {
    const form = radio.form;
    if (!form) return false;
    const submit = form.querySelector('button[type="submit"], input[type="submit"]');
    let anchor = submit;
    while (anchor && anchor.parentElement && anchor.parentElement !== form && ![...form.querySelectorAll(RADIO)].some(r => anchor.parentElement.contains(r))) anchor = anchor.parentElement;
    if (anchor && anchor.parentElement && !anchor.contains(radio)) anchor.parentElement.insertBefore(node, anchor);
    else form.append(node);
    return true;
  }
  function render() {
    const radio = document.querySelector(`${RADIO}:checked`);
    if (!radio) return;
    if (!panel || !panel.isConnected) { panel = build(); if (!place(panel, radio)) return; }
    const c = content();
    panel.dataset.tone = c.tone;
    const [badge, title] = panel.querySelectorAll('.ajar-head span');
    badge.textContent = c.badge; title.textContent = c.title;
    panel.querySelector('.ajar-text').textContent = c.text;
    const note = panel.querySelector('.ajar-note'); note.textContent = c.note; note.hidden = !c.note;
    const rec = panel.querySelector('.ajar-rec'); rec.textContent = c.recommended; rec.hidden = !c.recommended;
  }

  function choose(radio) {
    role = S.ROLE_BY_VALUE[radio.value] || radio.value;
    check();
    render();
  }
  document.addEventListener('change', event => {
    const radio = event.target;
    if (radio instanceof HTMLInputElement && radio.type === 'radio' && radio.name === 'role' && radio.checked) choose(radio);
  }, true);
  // The page can come back with a role already selected (back button), and the answer can start early.
  if (document.querySelector(RADIO)) { const chosen = document.querySelector(`${RADIO}:checked`); if (chosen) choose(chosen); else check(); }
})();
