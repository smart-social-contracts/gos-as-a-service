import assert from 'node:assert/strict';
import test from 'node:test';
import { dayOf, loadLegalText } from './legal-text.js';

const SET = ['We are us.', 'We moved.'].map((text) => [{ kind: 'title', text: 'Terms of Use' }, { kind: 'text', runs: [{ text }] }]);
const DATES = [Date.UTC(2026, 11, 28) / 1000, Date.UTC(2027, 0, 5) / 1000];
const NONE = { blocks: [], version: 0, versions: [], failed: false, missing: false };

/** A registry in which a controller set `texts`. */
const registry = (texts) => async (args) => {
  const { doc, version = texts.length } = JSON.parse(args);
  if (version > texts.length) return JSON.stringify({ success: false, error: `${doc} has no version ${version}` });
  return JSON.stringify({ success: true, doc, version, blocks: texts[version - 1] ?? [], versions: DATES.slice(0, texts.length) });
};

test('there is no text until a controller sets one, nor in a registry of an earlier release', async () => {
  assert.deepEqual(await loadLegalText(registry([]), 'terms'), NONE);
  const old = async () => { throw new Error("IC0536: Canister abc has no query method 'get_legal_text'"); };
  assert.deepEqual(await loadLegalText(old, 'signin'), NONE);
});

test('it is the latest text a controller set, or the version the address asks for', async () => {
  assert.deepEqual(await loadLegalText(registry(SET), 'terms'), { ...NONE, blocks: SET[1], version: 2, versions: DATES });
  assert.deepEqual(await loadLegalText(registry(SET), 'terms', '1'), { ...NONE, blocks: SET[0], version: 1, versions: DATES });
});

test('an address with a version that is not there shows the latest, and says so', async () => {
  for (const version of ['9', '0', 'x', '-1', '']) {
    const shown = await loadLegalText(registry(SET), 'terms', version);
    assert.deepEqual([shown.version, shown.missing], [2, true], version);
  }
});

test('a registry that fails or does not answer in time is a failure, not a missing text', async (t) => {
  t.mock.method(console, 'warn', () => {});
  const cases = [async () => { throw new Error('offline'); }, async () => null, () => new Promise(() => {})];
  for (const ask of cases) {
    for (const version of [null, '1']) assert.deepEqual(await loadLegalText(ask, 'terms', version, 20), { ...NONE, failed: true });
  }
});

test('a day is written in UTC', () => assert.equal(dayOf(DATES[0]), '2026-12-28'));
