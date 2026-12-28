import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { demoPrivacy, demoTerms } from './demo.js';
import { LEGAL_CONTACT_EMAIL } from './legal-info.js';
import { parseLegalText } from './legal-text.js';

const here = dirname(fileURLToPath(import.meta.url));
const [TERMS, PRIVACY] = ['terms', 'privacy'].map((doc) => parseLegalText(readFileSync(join(here, `${doc}.md`), 'utf8')));
const MAX_WORDS_PER_PAGE = 900;

function wordCount(text) {
  return text.sections
    .flatMap((section) => [section.heading, ...section.paragraphs])
    .join(' ')
    .split(/\s+/).length;
}

for (const [name, text, demo] of [['terms', TERMS, demoTerms(TERMS)], ['privacy', PRIVACY, demoPrivacy(PRIVACY)]]) {
  test(`${name}: one text, in English only, on production and on the demo`, () => {
    for (const shown of [text, demo]) {
      assert.deepEqual(Object.keys(shown).filter((key) => key !== 'lastUpdated'), ['title', 'alphaNotice', 'sections']);
      assert.ok(!/[ñáéíóú¿¡]/i.test(JSON.stringify(shown).replace(/València/g, '')), 'no Spanish text left');
    }
  });

  test(`${name}: stays short and names the contact address`, () => {
    assert.ok(wordCount(text) <= MAX_WORDS_PER_PAGE);
    assert.ok(JSON.stringify(text).includes(LEGAL_CONTACT_EMAIL));
  });
}

test('a legal page shows the English text whatever the page language, marked as English', () => {
  const page = readFileSync(join(here, '../components/LegalPage.svelte'), 'utf8');
  assert.doesNotMatch(page, /\$locale/, 'it does not pick a text by language');
  assert.match(page, /<article lang="en"[\s\S]*Last updated:[\s\S]*<\/article>/);
  for (const route of ['terms', 'privacy']) {
    const source = readFileSync(join(here, `../../routes/${route}/+page.svelte`), 'utf8');
    assert.match(source, new RegExp(`<LegalPage doc="${route}" own=\\{`));
  }
});
