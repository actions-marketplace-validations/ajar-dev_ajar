// The panel's words for Triage, Write and Maintain, from the report's fields through the site's own
// functions (lib/analysis.js modelFor, lib/story.js story and confirmedSummary). Nothing is written
// here about a repository: no report field, no sentence. A role with missing reads is never "safe".
import { modelFor, title } from './lib/analysis.js';
import { story, confirmedSummary } from './lib/story.js';

// Same words as the report's badge (web/site/js/report.js, badgeWords); tests/extension.test.mjs checks they match.
export const BADGE = { reachable: 'Not safe yet', blocked: 'No secret reached', approval: 'Needs approval', unknown: 'Not confirmed', unavailable: 'Role not available' };
export const TONE = { reachable: 'red', blocked: 'green', approval: 'orange', unknown: 'orange', unavailable: 'gray' };
const ROLES = ['triage', 'write', 'maintain'];

// "Recommended now: Triage". No role named when the report has none to name.
export function recommended(data) {
  const r = data.recommendation || {};
  if (r.role_now) return `Recommended now: ${title(r.role_now)}`;
  if (r.decision === 'no_role_needed') return 'Recommended now: no role needed';
  if (r.decision === 'grant_now' || r.decision === 'harden_first') return 'Recommended now: no role yet';
  return 'Recommended now: not confirmed yet';
}

// One or two sentences of the report's "What happened" (the first, "You checked ...", is the site's heading).
function sentences(data, role) {
  const rest = story(data, role).slice(1);
  return (rest.length > 2 ? [rest[0], rest.at(-1)] : rest).join(' ');
}

export function buildView(data) {
  const roles = {};
  for (const role of ROLES) {
    const model = modelFor(data, role);
    // Same condition as the site's "Run the check yourself as an admin" step: a read failed for a reason other than the plan.
    const hint = (data.unread || []).some(u => u?.plan !== true) ? `Run as an admin: ajar check ${data.repository.full_name}` : '';
    const note = [confirmedSummary(data, role), hint].filter(Boolean).join(' ');
    roles[role] = { tone: TONE[model.outcome] || 'orange', badge: BADGE[model.outcome] || BADGE.unknown, text: sentences(data, role), note };
  }
  return { recommended: recommended(data), roles };
}
