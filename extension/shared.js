// Plain data and text shared by the content script and the tests. A classic script (no import,
// no export): it only sets globalThis.AjarShared. Nothing here touches the page.
(() => {
  // Where "Full report" goes. The site does not read a repository from its address, so this is the site itself.
  const REPORT_URL = 'https://ajar-b57eed4.deployxa.online/';
  // The value of each radio on GitHub's invite form -> the role's name in Ajar's report.
  const ROLE_BY_VALUE = { pull: 'read', triage: 'triage', moderate: 'moderate', push: 'write', maintain: 'maintain', admin: 'admin' };
  const ROLE_LABEL = { read: 'Read', triage: 'Triage', moderate: 'Moderate', write: 'Write', maintain: 'Maintain', admin: 'Admin' };
  // The roles Ajar calculates. Everything else gets a fixed sentence and never a verdict.
  const COMPUTED = ['triage', 'write', 'maintain'];
  // The panel appears before the repository's visibility is known, so these sentences must be true for public and private repositories alike (Read: no "like anyone", which holds only for public ones).
  const FIXED = {
    read: { tone: 'gray', badge: 'Not calculated', text: 'Read can see the code; Ajar doesn’t calculate it.' },
    admin: { tone: 'gray', badge: 'Not calculated', text: 'Admin can do everything, including settings and secrets.' },
    moderate: { tone: 'gray', badge: 'Not modeled', text: "Ajar doesn't model GitHub's new Moderate role yet." },
  };
  const OTHER_ROLE = { tone: 'gray', badge: 'Not modeled', text: "Ajar doesn't model this role." };
  const LIMIT_KINDS = ['too_many_requests', 'ip_quota', 'ip_busy', 'busy', 'daily_limit', 'rate_limited', 'server_busy'];
  // /OWNER/REPO/invite_member -> "OWNER/REPO". Same shape the site accepts for a repository.
  function repoFromPath(pathname) {
    const m = String(pathname || '').match(/^\/([^/]+)\/([^/]+)\/invite_member\/?$/);
    if (!m || !/^[a-z\d](?:[a-z\d-]{0,37}[a-z\d])?$/i.test(m[1]) || !/^[\w.-]{1,100}$/.test(m[2]) || ['.', '..'].includes(m[2])) return null;
    return `${m[1]}/${m[2]}`;
  }
  // What the panel says when there is no report. Never a verdict, never "safe".
  function messageFor(kind, repo) {
    const run = `Run: ajar check ${repo}`;
    if (kind === 'not_found' || kind === 'private') return `Ajar can only check public repositories, and this one is private or couldn't be found. Nothing was concluded. ${run}`;
    if (kind === 'personal_account') return "This extension covers organization repositories only, and this one belongs to a personal account. Nothing was concluded.";
    if (LIMIT_KINDS.includes(kind)) return `The Ajar server has reached a check limit for now. Nothing was concluded. ${run}`;
    return `Ajar couldn't check this repository now. ${run}`;
  }
  globalThis.AjarShared = Object.freeze({ REPORT_URL, ROLE_BY_VALUE, ROLE_LABEL, COMPUTED, FIXED, OTHER_ROLE, repoFromPath, messageFor });
})();
