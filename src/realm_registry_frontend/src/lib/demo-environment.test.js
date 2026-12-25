import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';
import { environmentBar, isDemoEnvironment } from './demo-environment.js';

const ROOT = fileURLToPath(new URL('../../../../', import.meta.url));

test('each bar shows in its own environment only', () => {
  assert.equal(environmentBar('staging'), 'staging');
  assert.equal(environmentBar(' Staging '), 'staging');
  assert.equal(environmentBar('demo'), 'demo');
  for (const env of ['production', 'local', 'test']) assert.equal(environmentBar(env), null, env);
});

test('an environment that is missing or misspelled is said, never taken for production', () => {
  for (const env of ['', null, undefined, 'stagging', 'ic', 'prod', '$env.gos_environment']) {
    assert.equal(environmentBar(env, 'ic'), 'unknown', String(env));
  }
  assert.equal(environmentBar('', 'local'), null, 'a local replica needs no name');
});

test('demo and staging keep the demo privacy and terms; production does not', () => {
  assert.equal(isDemoEnvironment('demo'), true);
  assert.equal(isDemoEnvironment('staging'), true);
  assert.equal(isDemoEnvironment('ic'), false);
  assert.equal(isDemoEnvironment(undefined), false);
});

/** The bar each portal must show, by its address in the sheets. */
const BAR_BY_PORTAL = {
  'https://gos.earth': null,
  'https://staging.gos.earth': 'staging',
  'https://demo.gos.earth': 'demo',
  'https://test.gos.earth': null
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

test('every sheet gives its portal and its realms the bar of its own environment', () => {
  const seen = {};
  for (const name of readdirSync(ROOT).filter((file) => /^casals.*\.json$/.test(file))) {
    const sheet = JSON.parse(readFileSync(`${ROOT}/${name}`, 'utf8'));
    for (const [env, values] of Object.entries(sheet.environments)) {
      const ids = canisterIds(sheet, values, 'realm_registry_backend');
      const bar = environmentBar(ids.gos_environment, ids.network);
      // A realm opened at its own address shows the bar of the same environment (realms-gos, environmentBar.ts).
      assert.equal(canisterIds(sheet, values, 'realm_backend').gos_environment, ids.gos_environment, `${name} ${env}`);
      if (env === 'local') {
        assert.equal(bar, null, `${name} ${env}`);
        continue;
      }
      assert.ok(ids.portal_url in BAR_BY_PORTAL, `${name} ${env}: say here which bar ${ids.portal_url} must show`);
      assert.equal(bar, BAR_BY_PORTAL[ids.portal_url], `${name} ${env}`);
      seen[ids.portal_url] = true;
    }
  }
  for (const portal of ['https://gos.earth', 'https://staging.gos.earth', 'https://demo.gos.earth']) {
    assert.ok(seen[portal], `${portal} has a sheet`);
  }
});
