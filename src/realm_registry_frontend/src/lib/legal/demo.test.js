import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { isDemoEnvironment } from '../demo-environment.js';
import { demoPrivacy, demoTerms } from './demo.js';
import { PRIVACY } from './privacy.js';
import { TERMS } from './terms.js';

const here = dirname(fileURLToPath(import.meta.url));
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

test('the demo banner has one button, which hides all of it for the visit only, never for good', () => {
  const banner = readFileSync(join(here, '../components/DemoDataBanner.svelte'), 'utf8');
  const session = readFileSync(join(here, '../demo-banner-session.js'), 'utf8');
  assert.equal(banner.match(/<button/g).length, 1, 'one button, Hide: nothing folds it to a line any more');
  assert.match(banner, /<button[^>]*on:click=\{hide\}/);
  assert.doesNotMatch(banner, /collapse|localStorage/);
  assert.match(banner, /\{#if !hidden\}/);
  assert.match(banner, /hideForSession\(session\)/);
  assert.match(banner, /const session = \(\) => sessionStorage;/, 'hidden is kept in sessionStorage');
  assert.doesNotMatch(session, /localStorage/, 'never in localStorage, which would keep it hidden for good');
  assert.match(banner, /\{\$_\('demo_data_banner\.hide'\)\}/, 'its name is the visible word');
  assert.doesNotMatch(banner, /dismissBanner|dismiss_label/);
  assert.match(banner, /href="\/privacy"/);
  assert.match(banner, /href="\/terms"/);
  assert.match(banner, /mailto:\{LEGAL_CONTACT_EMAIL\}/);
  assert.match(banner, /use:topBannerInset/, 'the page lays itself out below it');
});

test('the layout shows the staging notice on staging and the demo banner on the demo, never the test-mode one there', () => {
  const layout = readFileSync(join(here, '../../routes/+layout.svelte'), 'utf8');
  // The test-mode banner exists in the portal's test build only (AGENTS.md, "Build variants").
  assert.match(
    layout,
    /\{#if stagingEnvironment\}\s*<StagingNotice \/>\s*\{:else if demoEnvironment\}\s*<DemoDataBanner \/>\s*\{:else if __GAAS_TEST_BUILD__\}\s*<TestModeBanner \/>/
  );
  assert.match(layout, /const demoEnvironment = showsDemoDataBanner\(CONFIG\.gos_environment\)/);
  assert.match(layout, /const stagingEnvironment = isStagingEnvironment\(CONFIG\.gos_environment\)/);
});

test('the staging notice is one line that names staging, with a per-tab Hide', () => {
  const notice = readFileSync(join(here, '../components/StagingNotice.svelte'), 'utf8');
  assert.match(notice, /\$_\('staging_notice\.text'\)/);
  assert.match(notice, /white-space: nowrap/);
  assert.match(notice, /use:topBannerInset/, 'the page lays itself out below it');
  assert.match(notice, /hideForSession\(session, KEY\)/);
  assert.match(notice, /\$_\('staging_notice\.hide'\)/, 'its own Hide string, translated');
  const en = JSON.parse(readFileSync(join(here, '../i18n/locales/en.json'), 'utf8'));
  assert.equal(en.staging_notice.text, 'Staging: test environment');
});
