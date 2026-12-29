import assert from 'node:assert/strict';
import test from 'node:test';
import { dayOf, loadLegalText } from './legal-text.js';

const BLOCKS = [{ kind: 'title', text: 'Terms of Use' }, { kind: 'text', runs: [{ text: 'We moved.' }] }];
const CHANGES = [{ set_at: Date.UTC(2026, 11, 28) / 1000, sha256: 'aa' }, { set_at: Date.UTC(2027, 0, 5) / 1000, sha256: 'bb' }];
const NONE = { blocks: [], changes: [], failed: false };

const registry = (blocks, changes) => async (args) => JSON.stringify({ success: true, ...JSON.parse(args), blocks, changes });

test('there is no text until a controller sets one, nor in a registry of an earlier release', async () => {
  assert.deepEqual(await loadLegalText(registry([], []), 'terms'), NONE);
  const old = async () => { throw new Error("IC0536: Canister abc has no query method 'get_legal_text'"); };
  assert.deepEqual(await loadLegalText(old, 'signin'), NONE);
});

test('it is the text a controller set, with the date and the checksum of each change', async () => {
  assert.deepEqual(await loadLegalText(registry(BLOCKS, CHANGES), 'terms'), { ...NONE, blocks: BLOCKS, changes: CHANGES });
});

test('a registry that fails or does not answer in time is a failure, not a missing text', async (t) => {
  t.mock.method(console, 'warn', () => {});
  const refuses = async () => '{"success": false, "error": "doc is one of terms, privacy, signin"}';
  for (const ask of [async () => { throw new Error('offline'); }, async () => null, () => new Promise(() => {}), refuses]) {
    assert.deepEqual(await loadLegalText(ask, 'terms', 20), { ...NONE, failed: true });
  }
});

test('a day is written in UTC', () => assert.equal(dayOf(CHANGES[0].set_at), '2026-12-28'));
