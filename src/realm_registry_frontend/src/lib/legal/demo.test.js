import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { isDemoEnvironment } from '../demo-environment.js';
import { demoPrivacy, demoTerms } from './demo.js';
import { parseLegalText } from './legal-text.js';

const [TERMS, PRIVACY] = ['terms', 'privacy'].map((doc) =>
  parseLegalText(readFileSync(new URL(`./${doc}.md`, import.meta.url), 'utf8'))
);

const text = (texts) => JSON.stringify(texts);

test('the demo privacy and terms are shown on the demo portal and on staging, never in production', () => {
  assert.ok(isDemoEnvironment('demo'));
  assert.ok(isDemoEnvironment(' Staging '));
  assert.ok(!isDemoEnvironment('production'));
  assert.ok(!isDemoEnvironment(''));
  assert.ok(!isDemoEnvironment(undefined));
});

test('the demo privacy policy adds the demo section last', () => {
  const production = text(PRIVACY);
  const privacy = demoPrivacy(PRIVACY);
  assert.equal(text(PRIVACY), production, 'the production text is unchanged');
  assert.equal(privacy.sections.length, PRIVACY.sections.length + 1);
  assert.equal(privacy.sections.at(-1).heading, '7. Demo environment');
  const all = text(privacy);
  for (const named of ['Google Fonts', 'unpkg.com', 'OpenStreetMap', 'OpenFreeMap', 'GitHub', 'DiceBear', 'Cloudflare']) {
    assert.ok(all.includes(named), `${named} is listed`);
  }
  assert.ok(all.includes('can be read by anyone'), 'the public logs are stated');
  assert.ok(all.includes('at least once every three months'));
  assert.equal(privacy.lastUpdated, '2026-12-08', 'a demo page carries the date of its additions');
  assert.equal(PRIVACY.lastUpdated, undefined);
});

test('the demo privacy policy names no subnet or node country, since the demo can be redeployed elsewhere', () => {
  const section = text(demoPrivacy(PRIVACY).sections.at(-1));
  for (const named of ['Belgium', 'Isle of Man', 'Lithuania', '4utr6', 'c4isl']) {
    assert.ok(!section.includes(named), `${named} is not named`);
  }
  assert.match(section, /the Internet Computer dashboard \(dashboard\.internetcomputer\.org\) shows where the nodes/, 'points to where the nodes are');
  assert.ok(section.includes('can change whenever we redeploy the demo'));
  assert.ok(section.includes('GDPR Art. 49(1)(b)'), 'the transfer basis stays');
});

test('the demo terms open with the addendum and drop "access is by invitation"', () => {
  const terms = demoTerms(TERMS);
  assert.equal(terms.sections[0].heading, 'Public demo');
  assert.ok(!text(terms).includes('Access is by invitation'));
  assert.ok(text(TERMS).includes('Access is by invitation'), 'production keeps it');
  assert.ok(text(terms).includes('You sign in with Internet Identity'), 'the rest of the paragraph stays');
  assert.equal(terms.lastUpdated, '2026-12-08', 'the demo terms carry the date of their additions');
  assert.ok(
    text(terms).includes('We may change, reset, redeploy or close the demo at any time, without notice.'),
    'the demo may change or end without notice'
  );
  assert.equal(TERMS.lastUpdated, undefined, 'production keeps its own date');
});
