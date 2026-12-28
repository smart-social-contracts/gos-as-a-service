import assert from 'node:assert/strict';
import test from 'node:test';
import { dayOf, loadLegalText, parseLegalText } from './legal-text.js';

const OWN = parseLegalText('# Terms of Use\n> Alpha version.\n## 1. Who we are\nUs.');
const SET = ['# Terms of Use\n\n## 1. Who we are\n\nWe are us.', '# Terms of Use\n\n## 1. Who we are\n\nWe moved.'];
const DATES = [Date.UTC(2026, 11, 28) / 1000, Date.UTC(2027, 0, 5) / 1000];

/** A registry in which a controller set `texts`; it records what it was asked. */
function registry(texts, asked = []) {
  return async (args) => {
    const { doc, version = texts.length } = JSON.parse(args);
    asked.push([doc, version]);
    if (version > texts.length) return JSON.stringify({ success: false, error: `${doc} has no version ${version}` });
    return JSON.stringify({ success: true, doc, version, text: texts[version - 1] ?? '', versions: DATES.slice(0, texts.length) });
  };
}

test('a plain text becomes a title, notices, headings and paragraphs, with or without blank lines', () => {
  const parsed = {
    title: 'Terms of Use',
    alphaNotice: 'Alpha. A draft.',
    sections: [
      { heading: '', paragraphs: ['Read this.'] },
      { heading: '1. Who', paragraphs: ['Us & <b>them</b>.', '#1 of many.'] },
    ],
  };
  const lines = ['# Terms of Use', '> Alpha.', '> A draft.', 'Read this.', '## 1. Who', '  Us & <b>them</b>.', '#1 of many.'];
  assert.deepEqual(parseLegalText(lines.join('\n')), parsed);
  assert.deepEqual(parseLegalText(lines.join('\r\n\r\n')), parsed);
});

test('the portal shows its own text until a controller sets one', async () => {
  assert.deepEqual(await loadLegalText(registry([]), 'terms', OWN), { text: OWN, version: 0, versions: [], failed: false, missing: false });
});

test('a registry of an earlier release, where nobody can set a text, is no failure', async () => {
  const old = async () => { throw new Error("IC0536: Canister abc has no query method 'get_legal_text'"); };
  assert.deepEqual(await loadLegalText(old, 'terms', OWN), { text: OWN, version: 0, versions: [], failed: false, missing: false });
  assert.equal((await loadLegalText(old, 'terms', OWN, '1')).missing, true);
});

test('it shows the latest text a controller set, with the day it was set', async () => {
  const { text, version, versions, failed, missing } = await loadLegalText(registry(SET), 'terms', OWN);
  assert.equal(text.sections[0].paragraphs[0], 'We moved.');
  assert.equal(text.lastUpdated, '2027-01-05');
  assert.deepEqual([version, versions, failed, missing], [2, DATES, false, false]);
});

test('the address may ask for an earlier version', async () => {
  const first = await loadLegalText(registry(SET), 'terms', OWN, '1');
  assert.deepEqual([first.text.sections[0].paragraphs[0], first.text.lastUpdated, first.version], ['We are us.', '2026-12-28', 1]);
  assert.equal(first.missing, false);
});

test('an address with a version that is not there shows the latest, and says so', async () => {
  for (const version of ['9', '0', 'x', '-1', '']) {
    const shown = await loadLegalText(registry(SET), 'terms', OWN, version);
    assert.deepEqual([shown.version, shown.missing], [2, true], version);
  }
});

test('a registry that fails or does not answer in time leaves the portal\'s own text, and says so', async () => {
  const warn = console.warn;
  console.warn = () => {};
  try {
    const cases = [async () => { throw new Error('offline'); }, async () => null, () => new Promise(() => {})];
    for (const ask of cases) {
      for (const version of [null, '1']) {
        assert.deepEqual(await loadLegalText(ask, 'terms', OWN, version, 20), { text: OWN, version: 0, versions: [], failed: true, missing: false });
      }
    }
  } finally {
    console.warn = warn;
  }
});

test('a day is written in UTC', () => assert.equal(dayOf(DATES[0]), '2026-12-28'));
