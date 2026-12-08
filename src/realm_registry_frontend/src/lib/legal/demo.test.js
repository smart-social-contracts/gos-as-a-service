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

test('the demo texts are shown on the demo portal and on staging, which shares its data, never in production', () => {
  assert.ok(isDemoEnvironment('demo'));
  assert.ok(isDemoEnvironment(' Staging '));
  assert.ok(!isDemoEnvironment('production'));
  assert.ok(!isDemoEnvironment(''));
  assert.ok(!isDemoEnvironment(undefined));
});

test('the demo privacy policy adds the demo section last, in English and Spanish', () => {
  const production = text(PRIVACY);
  const privacy = demoPrivacy(PRIVACY);
  assert.equal(text(PRIVACY), production, 'the production text is unchanged');
  for (const [locale, heading] of [['en', '7. Demo environment'], ['es', '7. Entorno de demostración']]) {
    const sections = privacy[locale].sections;
    assert.equal(sections.length, PRIVACY[locale].sections.length + 1);
    assert.equal(sections.at(-1).heading, heading);
  }
  const en = text(privacy.en);
  for (const named of ['Google Fonts', 'unpkg.com', 'OpenStreetMap', 'OpenFreeMap', 'GitHub', 'DiceBear', 'Cloudflare']) {
    assert.ok(en.includes(named), `${named} is listed`);
  }
  assert.ok(en.includes('can be read by anyone'), 'the public logs are stated');
  assert.ok(en.includes('at least once every three months'));
  assert.equal(privacy.en.lastUpdated, '2026-12-08', 'a demo page carries the date of its additions');
  assert.equal(PRIVACY.en.lastUpdated, undefined);
});

test('the demo privacy policy names no subnet or node country, since the demo can be redeployed elsewhere', () => {
  const privacy = demoPrivacy(PRIVACY);
  for (const locale of ['en', 'es']) {
    const section = text(privacy[locale].sections.at(-1));
    for (const named of ['Belgium', 'Bélgica', 'Isle of Man', 'Isla de Man', 'Lithuania', 'Lituania', '4utr6', 'c4isl']) {
      assert.ok(!section.includes(named), `${locale}: ${named} is not named`);
    }
    assert.ok(section.includes('dashboard.internetcomputer.org'), `${locale}: points to where the nodes are`);
  }
  assert.ok(text(privacy.en).includes('can change whenever we redeploy the demo'));
  assert.ok(text(privacy.es).includes('pueden cambiar cada vez que volvemos a desplegar la demo'));
  assert.ok(text(privacy.en).includes('GDPR Art. 49(1)(b)'), 'the transfer basis stays');
});

test('the demo terms open with the addendum and drop "access is by invitation"', () => {
  const terms = demoTerms(TERMS);
  assert.equal(terms.en.sections[0].heading, 'Public demo');
  assert.equal(terms.es.sections[0].heading, 'Demo pública');
  assert.ok(!text(terms.en).includes('Access is by invitation'));
  assert.ok(!text(terms.es).includes('El acceso es por invitación'));
  assert.ok(text(TERMS.en).includes('Access is by invitation'), 'production keeps it');
  assert.ok(text(terms.en).includes('You sign in with Internet Identity'), 'the rest of the paragraph stays');
  assert.equal(terms.en.lastUpdated, '2026-12-08', 'the demo terms carry the date of their additions');
  assert.ok(
    text(terms.en).includes('We may change, reset, redeploy or close the demo at any time, without notice.'),
    'the demo may change or end without notice'
  );
  assert.ok(
    text(terms.es).includes('Podemos modificar, reiniciar, volver a desplegar o cerrar la demo en cualquier momento y sin previo aviso.')
  );
  assert.equal(TERMS.en.lastUpdated, undefined, 'production keeps its own date');
});

test('the demo banner can be folded, and hidden for the visit only, never for good', () => {
  const banner = readFileSync(join(here, '../components/DemoDataBanner.svelte'), 'utf8');
  const session = readFileSync(join(here, '../demo-banner-session.js'), 'utf8');
  assert.match(banner, /aria-expanded=\{!collapsed\}/);
  assert.equal(banner.match(/<button/g).length, 2, 'a fold button and a hide button');
  assert.match(banner, /\{#if !hidden\}/);
  assert.match(banner, /hideForSession\(session\)/);
  assert.match(banner, /const session = \(\) => sessionStorage;/, 'hidden is kept in sessionStorage');
  assert.doesNotMatch(session, /localStorage/, 'never in localStorage, which would keep it hidden for good');
  assert.match(banner, /aria-label=\{\$_\('demo_data_banner\.close'\)\}/);
  assert.doesNotMatch(banner, /dismissBanner|dismiss_label/);
  assert.match(banner, /href="\/privacy"/);
  assert.match(banner, /href="\/terms"/);
  assert.match(banner, /mailto:\{LEGAL_CONTACT_EMAIL\}/);
  assert.match(banner, /use:topBannerInset/, 'the page lays itself out below it');
});

test('the layout shows the demo banner instead of the test-mode one on a demo environment', () => {
  const layout = readFileSync(join(here, '../../routes/+layout.svelte'), 'utf8');
  // The test-mode banner exists in the portal's test build only (AGENTS.md, "Build variants").
  assert.match(
    layout,
    /\{#if demoEnvironment\}\s*<DemoDataBanner \/>\s*\{:else if __GAAS_TEST_BUILD__\}\s*<TestModeBanner \/>/
  );
});
