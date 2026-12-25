import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  effectiveListingStatus,
  indexCreatedRealmsByBackend,
  isRealmInSetup,
  recordToRow,
  unlistedFromRecord,
  preferredVisitUrl,
  registryEntryForDeployment,
} from './user-created-realms.js';

test('effectiveListingStatus treats absent status as live', () => {
  assert.equal(effectiveListingStatus(null), 'live');
  assert.equal(effectiveListingStatus({}), 'live');
  assert.equal(effectiveListingStatus({ listing_status: '' }), 'live');
});

test('effectiveListingStatus recognizes setup', () => {
  assert.equal(effectiveListingStatus({ listing_status: 'setup' }), 'setup');
  assert.equal(effectiveListingStatus({ listing_status: 'SETUP' }), 'setup');
});

test('effectiveListingStatus maps unknown values to live', () => {
  assert.equal(effectiveListingStatus({ listing_status: 'pending' }), 'live');
});

test('isRealmInSetup is true only for setup listings', () => {
  assert.equal(isRealmInSetup({ listing_status: 'setup' }), true);
  assert.equal(isRealmInSetup({ listing_status: 'live' }), false);
  assert.equal(isRealmInSetup(undefined), false);
});

test('registryEntryForDeployment joins by backend_canister_id', () => {
  const backendId = 'backend-principal-abc';
  const registryByBackend = indexCreatedRealmsByBackend([
    {
      id: backendId,
      name: 'My Realm',
      url: 'https://portal.example/r/my-realm/',
      frontend_canister_id: 'frontend-principal',
      listing_status: 'setup',
    },
  ]);
  const deployment = {
    deployment_id: 'job-1',
    backend_canister_id: backendId,
    raw_status: 'completed',
    status: 'completed',
  };
  const entry = registryEntryForDeployment(deployment, registryByBackend);
  assert.ok(entry);
  assert.equal(entry.id, backendId);
  assert.equal(entry.listing_status, 'setup');
  assert.equal(isRealmInSetup(entry), true);
});

test('completed deployment without registry row is not in setup', () => {
  const deployment = {
    deployment_id: 'job-2',
    backend_canister_id: 'missing-backend',
    raw_status: 'completed',
  };
  const entry = registryEntryForDeployment(deployment, indexCreatedRealmsByBackend([]));
  assert.equal(entry, null);
  assert.equal(isRealmInSetup(entry), false);
});

const completedJob = {
  deployment_id: 'job-3',
  backend_canister_id: 'mkkas-iiaaa-aaaas-qhidq-cai',
  frontend_canister_id: 'nhee4-haaaa-aaaas-qhiea-cai',
  raw_status: 'completed',
  realm_url: 'https://nhee4-haaaa-aaaas-qhiea-cai.icp0.io',
};

test('preferredVisitUrl opens the portal URL the registry records', () => {
  const entry = { id: completedJob.backend_canister_id, url: 'https://staging.gos.earth/r/staging-test-20-dec' };
  assert.equal(
    preferredVisitUrl(completedJob, entry, 'https://elsewhere.example/r/other'),
    'https://staging.gos.earth/r/staging-test-20-dec/',
  );
});

test('preferredVisitUrl falls back to the manifest portal URL, not the canister link', () => {
  assert.equal(
    preferredVisitUrl(completedJob, null, 'https://staging.gos.earth/r/staging-test-20-dec'),
    'https://staging.gos.earth/r/staging-test-20-dec/',
  );
  assert.equal(
    preferredVisitUrl(completedJob, { url: '' }, ' https://staging.gos.earth/r/staging-test-20-dec/ '),
    'https://staging.gos.earth/r/staging-test-20-dec/',
  );
});

test('preferredVisitUrl uses the canister link only when no portal URL is known', () => {
  assert.equal(preferredVisitUrl(completedJob, null, ''), 'https://nhee4-haaaa-aaaas-qhiea-cai.icp0.io');
  assert.equal(preferredVisitUrl(completedJob, null), 'https://nhee4-haaaa-aaaas-qhiea-cai.icp0.io');
  assert.equal(preferredVisitUrl({ raw_status: 'completed' }, null, ''), null);
});

test('preferredVisitUrl never opens the backend canister a registry row falls back to', () => {
  const entry = {
    id: completedJob.backend_canister_id,
    url: 'https://mkkas-iiaaa-aaaas-qhidq-cai.icp0.io/',
  };
  assert.equal(
    preferredVisitUrl(completedJob, entry, 'https://staging.gos.earth/r/staging-test-20-dec'),
    'https://staging.gos.earth/r/staging-test-20-dec/',
  );
  assert.equal(preferredVisitUrl(completedJob, entry, ''), 'https://nhee4-haaaa-aaaas-qhiea-cai.icp0.io');
});

test('unlistedFromRecord reads the registry\'s opt bool; an older registry\'s [] says nothing', () => {
  assert.equal(unlistedFromRecord({ unlisted: [true] }), true);
  assert.equal(unlistedFromRecord({ unlisted: [false] }), false);
  assert.equal(unlistedFromRecord({ unlisted: [] }), null);
  assert.equal(unlistedFromRecord({}), null);
  assert.equal(unlistedFromRecord(null), null);
});

test('the dashboard row carries the registry\'s unlisted flag', () => {
  const record = { id: 'mkkas-iiaaa-aaaas-qhidq-cai', name: 'Staging Test 20 Dec', listing_status: 'setup' };
  assert.equal(recordToRow({ ...record, unlisted: [true] }).unlisted, true);
  assert.equal(recordToRow({ ...record, unlisted: [false] }).unlisted, false);
  assert.equal(recordToRow({ ...record, unlisted: [] }).unlisted, null);
  assert.equal(recordToRow(record).unlisted, null);
});

test('the dashboard card tags an unlisted realm, and the deployment page says so only when the registry does', () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const card = readFileSync(join(here, '../routes/my-dashboard/+page.svelte'), 'utf8');
  assert.match(
    card,
    /\{#if registryEntry\?\.unlisted === true\}\s*<span class="registry-badge unlisted"[^>]*>\s*\{\$_\('dashboard\.unlisted'\)\}/,
  );
  const details = readFileSync(join(here, '../routes/my-dashboard/deployments/+page.svelte'), 'utf8');
  assert.match(details, /\{#if registryEntry && registryEntry\.unlisted !== null\}/);
});

test('a realm is linked only at an https address', async () => {
	const { preferredVisitUrl, visitHref } = await import('./user-created-realms.js');
	for (const bad of ['javascript:alert(1)', 'data:text/html,<script>x</script>', 'http://evil.example/', 'ftp://x/', ' ', 'gos.earth/r/x']) {
		assert.equal(visitHref(bad), null, bad);
	}
	assert.equal(visitHref('https://gos.earth/r/agora/'), 'https://gos.earth/r/agora/');
	assert.equal(visitHref('http://abc.localhost:8000/'), null, 'not while the portal runs elsewhere');
	const deployment = { backend_canister_id: 'bkyz2-fmaaa-aaaaa-qaaaq-cai', realm_url: 'javascript:alert(1)' };
	assert.equal(preferredVisitUrl(deployment, { id: deployment.backend_canister_id, url: 'javascript:alert(1)' }, 'data:text/html,x'), null);
	assert.equal(preferredVisitUrl(deployment, { id: deployment.backend_canister_id, url: 'javascript:alert(1)' }, 'https://gos.earth/r/agora'), 'https://gos.earth/r/agora/');
});
