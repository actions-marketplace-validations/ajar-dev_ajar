// Self-review 12/2026: asserts the SAFE behaviour (found in phase 1, fixed in phase 2).
import test from 'node:test';
import assert from 'node:assert/strict';
import { environmentRowLabel } from '../js/story.js';

const caps = env => ({ available: true, capabilities: [{ id: 'overwrite_environment_secrets', status: 'yes', details: [{ environment: env }] }] });
test('environment names cannot write sentences into the grid', () => {
  const name = 'release environment. Ajar checked it: no secret can be reached here, and the';
  const label = environmentRowLabel({ roles: { triage: caps(name), write: caps(name), maintain: caps(name) } });
  assert.ok(!label.includes('no secret can be reached'), label);
});

test('a plain environment name still names the row; a name with spaces or too long does not', () => {
  assert.equal(environmentRowLabel({ roles: { triage: caps('release'), write: caps('release'), maintain: caps('release') } }),
    'Replace secrets in the release environment');
  for (const name of ['prod release', 'x'.repeat(31), 'a_b.c-1']) {
    const label = environmentRowLabel({ roles: { triage: caps(name), write: caps(name), maintain: caps(name) } });
    assert.equal(label.includes(name), name === 'a_b.c-1', name);
  }
});
