import assert from 'node:assert/strict';
import test from 'node:test';
import {
  MAX_MANIFEST_ESCAPED_CHARS,
  buildRealmDeploymentManifest,
  escapedManifestSize,
  networkInfra,
  realmsReleaseAssetName,
  slugify,
} from './deployment-manifest-core.js';

test('realmsReleaseAssetName keeps old names and stamps v0.6.1+', () => {
  assert.equal(realmsReleaseAssetName('realm_backend.wasm.gz', 'v0.4.0'), 'realm_backend.wasm.gz');
  assert.equal(realmsReleaseAssetName('realm_backend.wasm.gz', 'v0.6.0'), 'realm_backend.wasm.gz');
  assert.equal(realmsReleaseAssetName('realm_backend.wasm.gz', 'v0.6.1'), 'realm-backend-v0.6.1.wasm.gz');
  assert.equal(realmsReleaseAssetName('realm_frontend.tar.gz', '0.7.0'), 'realm-frontend-v0.7.0.tar.gz');
  assert.equal(realmsReleaseAssetName('realm_frontend.tar.gz', 'v1.0.0'), 'realm-frontend-v1.0.0.tar.gz');
  assert.equal(realmsReleaseAssetName('realm_backend.wasm.gz', 'main'), 'realm_backend.wasm.gz');
});

// CONFIG as resolved from the conductor-written /canister_ids.js of one deployment.
const TEST_CONFIG = {
  default_deploy_queue_network: 'local',
  casals_section: 'Deployments',
  portal_base_url: 'http://portal.localhost:8000',
};

test('buildRealmDeploymentManifest omits codex, token, and branding', () => {
  const manifest = buildRealmDeploymentManifest(
    {
      name: 'Test Realm',
      slug: 'test-realm',
      gos_implementation: 'realms-gos',
      deploy_version: '0.4.0',
      codex_package_name: 'syntropia',
      token_mode: 'new',
      token_name: 'Test Token',
      token_symbol: 'TST',
    },
    'staging',
    TEST_CONFIG,
    { deployVersion: '0.4.0', useCasals: false },
  );

  assert.equal(manifest.name, 'Test Realm');
  assert.equal(manifest.network, 'staging');
  assert.equal(manifest.gos_environment, undefined);
  assert.equal(manifest.deploy_version, '0.4.0');
  assert.equal(manifest.gos.implementation, 'realms-gos');
  assert.equal(manifest.realm.name, 'Test Realm');
  assert.equal(manifest.federation.slug, 'test-realm');
  assert.equal(manifest.realm.codex, undefined);
  assert.equal(manifest.realm.token, undefined);
  assert.equal(manifest.branding, undefined);
});

test('buildRealmDeploymentManifest slugifies custom slug for federation', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'My Realm', slug: 'Custom_Slug Name!' },
    'demo',
    TEST_CONFIG,
    { useCasals: false },
  );

  assert.equal(manifest.federation.slug, slugify('Custom_Slug Name!'));
});

test('slugify transliterates accents instead of dropping them', () => {
  assert.equal(slugify('València'), 'valencia');
  assert.equal(slugify('Çà i Ñoño'), 'ca-i-nono');
});

test('casals block names the stand only (WASMs come from the stand_template)', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'Main Realm', gos_implementation: 'realms-gos' },
    'staging',
    TEST_CONFIG,
    { deployVersion: 'main', useCasals: true },
  );
  assert.deepEqual(manifest.casals, { section: 'Deployments', stand: 'main-realm' });
  assert.equal(manifest.deploy_version, 'main');
});

test('monad-gos still carries its gos block without casals wasm keys', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'Monad GOS Realm', gos_implementation: 'monad-gos' },
    'staging',
    TEST_CONFIG,
    { deployVersion: '0.4.0', useCasals: true },
  );
  assert.equal(manifest.gos.implementation, 'monad-gos');
  assert.equal(manifest.gos.loader_profile, 'monad-iframe-v1');
  assert.equal(manifest.gos.ggg_conformance, '1.0');
  assert.equal(manifest.deploy_version, '0.4.0');
  assert.equal(manifest.casals.backend_wasm_key, undefined);
  assert.equal(manifest.casals.frontend_wasm_key, undefined);
});

test('networkInfra returns null without GaaS-owned infra fields', () => {
  assert.equal(networkInfra('test', {}), null);
  assert.equal(networkInfra('staging', {}), null);
  assert.equal(networkInfra('demo', {}), null);
});

test('networkInfra includes ii_derivation_origin when configured', () => {
  const infra = networkInfra('test', { ii_derivation_origin: 'https://test.gos.earth' });
  assert.deepEqual(infra, { ii_derivation_origin: 'https://test.gos.earth' });
  assert.equal(infra.file_registry_canister_id, undefined);
  assert.equal(infra.marketplace_canister_id, undefined);
});

test('casals block omits subnet keys by default', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'Auto Realm', gos_implementation: 'realms-gos', subnet_choice: 'automatic' },
    'ic',
    TEST_CONFIG,
    { useCasals: true },
  );
  assert.equal(manifest.casals.subnet, undefined);
  assert.equal(manifest.casals.subnet_type, undefined);
});

test('casals block emits subnet_type european', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'EU Realm', gos_implementation: 'realms-gos', subnet_choice: 'european' },
    'ic',
    TEST_CONFIG,
    { useCasals: true },
  );
  assert.equal(manifest.casals.subnet_type, 'european');
  assert.equal(manifest.casals.subnet, undefined);
});

test('casals block emits explicit subnet id', () => {
  const manifest = buildRealmDeploymentManifest(
    {
      name: 'Pinned Subnet Realm',
      gos_implementation: 'realms-gos',
      subnet_choice: 'other',
      subnet_id: 'abc12-xyz34-abcde-abcdef-abc',
    },
    'ic',
    TEST_CONFIG,
    { useCasals: true },
  );
  assert.equal(manifest.casals.subnet, 'abc12-xyz34-abcde-abcdef-abc');
  assert.equal(manifest.casals.subnet_type, undefined);
});

test('casals block never emits empty subnet strings', () => {
  const manifest = buildRealmDeploymentManifest(
    {
      name: 'Empty Subnet Realm',
      gos_implementation: 'realms-gos',
      subnet_choice: 'other',
      subnet_id: '   ',
    },
    'ic',
    TEST_CONFIG,
    { useCasals: true },
  );
  assert.equal(manifest.casals.subnet, undefined);
  assert.equal(manifest.casals.subnet_type, undefined);
});

test('the wizard sends no test_flags of its own — the registry stamps the environment\'s', () => {
  for (const [network, config] of [
    ['local', { ...TEST_CONFIG, can_test_mode: true }],
    ['local', TEST_CONFIG],
    ['ic', { ...TEST_CONFIG, can_test_mode: false }],
    ['staging', { ...TEST_CONFIG, can_test_mode: true }],
    ['test', { ...TEST_CONFIG, can_test_mode: true }],
  ]) {
    const manifest = buildRealmDeploymentManifest(
      { name: 'Any Realm', gos_implementation: 'realms-gos' },
      network,
      config,
      { useCasals: false },
    );
    assert.equal(manifest.test_flags, undefined, network);
    assert.equal(manifest.can_test_mode, config.can_test_mode === true ? true : undefined);
  }
});

test('gos_environment is copied from config and is not the IC network', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'Env Realm', slug: 'env-realm' },
    'ic',
    { ...TEST_CONFIG, gos_environment: 'Staging' },
    { useCasals: false },
  );
  assert.equal(manifest.network, 'ic');
  assert.equal(manifest.gos_environment, 'staging');
});

test('federation.portal_url comes from the configured portal, never a host table', () => {
  const withPortal = buildRealmDeploymentManifest(
    { name: 'Portal Realm', slug: 'portal-realm' },
    'ic',
    { ...TEST_CONFIG, portal_base_url: 'https://gos.earth/' },
    { useCasals: false },
  );
  assert.equal(withPortal.federation.portal_url, 'https://gos.earth/r/portal-realm');

  const withoutPortal = buildRealmDeploymentManifest(
    { name: 'Portal Realm', slug: 'portal-realm' },
    'staging',
    { ...TEST_CONFIG, portal_base_url: '' },
    { useCasals: false },
  );
  assert.equal(withoutPortal.federation.portal_url, '');
  assert.equal(withoutPortal.network, 'staging');
});

test('an unknown network stays empty rather than becoming an environment', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'No Net Realm' },
    '',
    TEST_CONFIG,
    { useCasals: false },
  );
  assert.equal(manifest.network, '');
});

test('buildRealmDeploymentManifest includes founder from formData', () => {
  const manifest = buildRealmDeploymentManifest(
    {
      name: 'Founder Realm',
      gos_implementation: 'realms-gos',
      founder: 'aaaaa-aa',
    },
    'staging',
    TEST_CONFIG,
    { useCasals: false },
  );
  assert.equal(manifest.founder, 'aaaaa-aa');
});

test('buildRealmDeploymentManifest omits founder when blank', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'No Founder Realm', gos_implementation: 'realms-gos' },
    'staging',
    TEST_CONFIG,
    { useCasals: false, founder: '' },
  );
  assert.equal(manifest.founder, undefined);
});

test('the manifest carries the default manifesto and welcome when the form has none', () => {
  const manifest = buildRealmDeploymentManifest({ name: 'Plain Realm' }, 'staging', TEST_CONFIG);

  assert.equal(manifest.realm.manifesto, 'Welcome to Plain Realm.');
  assert.equal(manifest.realm.welcome_message, 'Welcome to Plain Realm!');
});

test('the manifest takes the manifesto and welcome message from the form', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'River', manifesto: 'We share the river.', welcome_message: 'Hello, neighbour!' },
    'staging',
    TEST_CONFIG,
  );

  assert.equal(manifest.realm.manifesto, 'We share the river.');
  assert.equal(manifest.realm.welcome_message, 'Hello, neighbour!');
});

test('a blank manifesto or welcome message falls back to the default', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'River', manifesto: '  \n ', welcome_message: '' },
    'staging',
    TEST_CONFIG,
  );

  assert.equal(manifest.realm.manifesto, 'Welcome to River.');
  assert.equal(manifest.realm.welcome_message, 'Welcome to River!');
});

test('the manifest records the assistant that prepared the realm, and only when there is one', () => {
  const stamp = { id: 'req1', client_name: 'Claude', delegate: 'aaaaa-aa' };

  const prepared = buildRealmDeploymentManifest({ name: 'River' }, 'staging', TEST_CONFIG, {
    assistantRequest: stamp,
  });
  const ordinary = buildRealmDeploymentManifest({ name: 'River' }, 'staging', TEST_CONFIG);

  assert.deepEqual(prepared.assistant_request, stamp);
  assert.equal('assistant_request' in ordinary, false);
});

test('escapedManifestSize counts ASCII as it is', () => {
  const manifest = { name: 'abc', n: ['x'] };

  assert.equal(escapedManifestSize(manifest), JSON.stringify(manifest).length);
});

// Python: len(json.dumps(m, separators=(",", ":"))) == 71 for this manifest, with every non-ASCII
// character (and DEL) as \uXXXX and an astral character as two surrogate escapes.
test('escapedManifestSize counts a non-ASCII character as Python escapes it', () => {
  assert.equal(escapedManifestSize({ name: 'Ñandú 河 😀', a: ['x\u007f', 'é'] }), 71);
});

test('a long manifesto in a non-Latin script goes over the cap, in Latin script it does not', () => {
  const chinese = buildRealmDeploymentManifest({ name: 'River', manifesto: '河'.repeat(2000) }, 'staging', TEST_CONFIG);
  const english = buildRealmDeploymentManifest({ name: 'River', manifesto: 'a'.repeat(2000) }, 'staging', TEST_CONFIG);

  assert.ok(escapedManifestSize(chinese) > MAX_MANIFEST_ESCAPED_CHARS);
  assert.ok(escapedManifestSize(english) < MAX_MANIFEST_ESCAPED_CHARS);
});

test('the manifest says realm.unlisted only when the box is ticked', () => {
  const listed = buildRealmDeploymentManifest({ name: 'River' }, 'staging', TEST_CONFIG);
  assert.equal('unlisted' in listed.realm, false);
  const unticked = buildRealmDeploymentManifest({ name: 'River', unlisted: false }, 'staging', TEST_CONFIG);
  assert.equal('unlisted' in unticked.realm, false);
  const unlisted = buildRealmDeploymentManifest({ name: 'River', unlisted: true }, 'staging', TEST_CONFIG);
  assert.equal(unlisted.realm.unlisted, true);
});


test('the manifest names the version as the catalog writes it, in both fields', () => {
  for (const version of ['0.8.3', '0.8.3-rc7', 'main']) {
    const manifest = buildRealmDeploymentManifest(
      { name: 'Quiet Cove', gos_implementation: 'realms-gos', deploy_version: version }, 'local', TEST_CONFIG);
    assert.equal(manifest.deploy_version, version);
    assert.equal(manifest.gos.version, version);
  }
});

test('a manifest without a chosen version names none, rather than main', () => {
  const manifest = buildRealmDeploymentManifest({ name: 'Quiet Cove', gos_implementation: 'realms-gos' }, 'local', {
    ...TEST_CONFIG,
    default_deploy_version: 'main',
  });
  assert.equal(manifest.deploy_version, '');
  assert.equal(manifest.gos.version, '');
});

test('the manifest orders no codex and no extension: the setup wizard installs them from the list', () => {
  const manifest = buildRealmDeploymentManifest(
    { name: 'Quiet Cove', gos_implementation: 'realms-gos', deploy_version: '0.8.3' }, 'local', TEST_CONFIG);
  assert.equal(manifest.realm.codex, undefined);
  assert.deepEqual(manifest.realm.extensions, []);
});
