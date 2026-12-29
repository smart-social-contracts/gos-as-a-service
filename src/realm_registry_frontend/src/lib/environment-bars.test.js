import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';
import { BAR_LINKS, alphaMessage, environmentBars } from './environment-bars.js';

const ROOT = fileURLToPath(new URL('../../../../', import.meta.url));
const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
const locale = (name) => JSON.parse(read(`./i18n/locales/${name}.json`));

test('the Alpha bar is on every environment, and below it staging and the demo each have their own', () => {
  assert.deepEqual(environmentBars('production'), ['alpha']);
  assert.deepEqual(environmentBars('staging'), ['alpha', 'staging']);
  assert.deepEqual(environmentBars(' Staging '), ['alpha', 'staging']);
  assert.deepEqual(environmentBars('demo'), ['alpha', 'demo']);
  for (const env of ['local', 'test']) assert.deepEqual(environmentBars(env), [], env);
});

test('after the alpha release no environment shows the Alpha bar, and each keeps its own', () => {
  const after = (env, network) => environmentBars(env, network, false);
  assert.deepEqual(['production', 'staging', 'demo', 'test'].map((env) => after(env)), [[], ['staging'], ['demo'], []]);
  assert.deepEqual([after('', 'ic'), after('', 'local')], [['unknown'], []]);
});

test('an environment that is missing or misspelled is said, never taken for production', () => {
  for (const env of ['', null, undefined, 'stagging', 'ic', 'prod', '$env.gos_environment']) {
    assert.deepEqual(environmentBars(env, 'ic'), ['alpha', 'unknown'], String(env));
  }
  assert.deepEqual(environmentBars('', 'local'), [], 'a local replica needs no name');
});

test("the Alpha message is the controller's in the visitor's language, else in English, else the portal's own", () => {
  const set = { en: 'New', es: 'Nuevo' };
  assert.equal(alphaMessage(set, 'es', 'own'), 'Nuevo');
  assert.equal(alphaMessage(set, 'zh-CN', 'own'), 'New');
  assert.equal(alphaMessage(set, null, 'own'), 'New');
  assert.equal(alphaMessage({ es: 'Nuevo' }, 'en', 'own'), 'own');
  assert.equal(alphaMessage({}, 'es', 'own'), 'own');
});

test('every bar has its word and message, and every link its text, in English at least', () => {
  const en = locale('en');
  for (const [bar, links] of Object.entries(BAR_LINKS)) {
    assert.ok(en.environment_bar[bar].label && en.environment_bar[bar].message, bar);
    for (const { text } of links) assert.ok(text.split('.').reduce((o, key) => o?.[key], en), text);
  }
  assert.deepEqual(
    [en.environment_bar.alpha, en.environment_bar.staging, en.environment_bar.demo].map((b) => b.label),
    ['Alpha version', 'Staging', 'Demo']
  );
  assert.equal(en.environment_bar.caution, 'CAUTION:');
  assert.equal(en.environment_bar.alpha.message, 'use with caution.');
  assert.match(en.environment_bar.demo.message, /Simulated data.*real personal data/);
});

test('the Alpha and demo bars link the Privacy Policy and the Terms, one after the other', () => {
  for (const bar of ['alpha', 'demo']) {
    const hrefs = BAR_LINKS[bar].map(({ href }) => href);
    const privacy = hrefs.indexOf('/privacy');
    assert.deepEqual(hrefs.slice(privacy, privacy + 2), ['/privacy', '/terms'], bar);
  }
});

test('one component shows them on every page, as text, above the page, each with its Hide for the visit only', () => {
  const layout = read('../routes/+layout.svelte');
  assert.match(layout, /const bars = environmentBars\(CONFIG\.gos_environment, CONFIG\.deploy_queue_network\)/);
  // The test-mode banner exists in the portal's test build only (AGENTS.md, "Build variants").
  assert.match(layout, /\{#if bars\.length\}\s*<EnvironmentBars \{bars\} \/>\s*\{:else if __GAAS_TEST_BUILD__\}\s*<TestModeBanner \/>/);
  const component = read('./components/EnvironmentBars.svelte');
  assert.doesNotMatch(component, /@html|localStorage/);
  assert.match(component, /class="environment-bars" use:topBannerInset/, 'the page lays itself out below all of them');
  assert.match(component, /\{#if bar === 'staging' \|\| bar === 'demo'\}<strong>\{\$_\('environment_bar\.caution'\)\}/);
  assert.match(component, /bar === 'alpha' \? alphaMessage\(/, 'only the Alpha message can be changed');
  assert.doesNotMatch(read('../routes/+page.svelte'), /alpha_access|invitation_mode/i, 'no box on the home page');
});

/** The bars each portal must show, by its address in the sheets. */
const BARS_BY_PORTAL = {
  'https://gos.earth': ['alpha'],
  'https://staging.gos.earth': ['alpha', 'staging'],
  'https://demo.gos.earth': ['alpha', 'demo'],
  'https://test.gos.earth': []
};

/**
 * A frontend's `/canister_ids.js` as the conductor writes it: the sheet's text with the environment's values in it.
 * `names` picks the frontend by the canister its file names: the portal's or a realm's.
 */
function canisterIds(sheet, environment, names) {
  const entries = JSON.stringify(sheet).match(/"\/canister_ids\.js":"(?:[^"\\]|\\.)*"/g) || [];
  const files = entries.map((entry) => JSON.parse(`{${entry}}`)['/canister_ids.js']);
  const own = files.filter((text) => text.includes(`${names}:`));
  assert.equal(own.length, 1, `one ${names} file in the sheet`);
  const text = own[0].replace(/\$env\.(\w+)/g, (token, key) => environment[key] ?? token);
  const context = vm.createContext({});
  vm.runInContext(text, context);
  return context.__CANISTER_IDS;
}

test('every sheet gives its portal and its realms the bars of its own environment', () => {
  const seen = {};
  for (const name of readdirSync(ROOT).filter((file) => /^casals.*\.json$/.test(file))) {
    const sheet = JSON.parse(readFileSync(`${ROOT}/${name}`, 'utf8'));
    for (const [env, values] of Object.entries(sheet.environments)) {
      const ids = canisterIds(sheet, values, 'realm_registry_backend');
      const bars = environmentBars(ids.gos_environment, ids.network);
      // A realm opened at its own address shows the bar of the same environment (realms-gos, environmentBar.ts).
      assert.equal(canisterIds(sheet, values, 'realm_backend').gos_environment, ids.gos_environment, `${name} ${env}`);
      if (env === 'local') {
        assert.deepEqual(bars, [], `${name} ${env}`);
        continue;
      }
      assert.ok(ids.portal_url in BARS_BY_PORTAL, `${name} ${env}: say here which bars ${ids.portal_url} must show`);
      assert.deepEqual(bars, BARS_BY_PORTAL[ids.portal_url], `${name} ${env}`);
      seen[ids.portal_url] = true;
    }
  }
  for (const portal of ['https://gos.earth', 'https://staging.gos.earth', 'https://demo.gos.earth']) {
    assert.ok(seen[portal], `${portal} has a sheet`);
  }
});
