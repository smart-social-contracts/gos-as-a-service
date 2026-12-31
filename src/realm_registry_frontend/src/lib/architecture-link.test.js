import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { architectureHref, casalsFrontendUrl } from './architecture-link.js';

const here = dirname(fileURLToPath(import.meta.url));
const headerSource = readFileSync(
	join(here, 'components/RegistryHeader.svelte'),
	'utf-8'
);
const pageSource = readFileSync(join(here, '../routes/+page.svelte'), 'utf-8');
const idsSource = readFileSync(join(here, '../../../../canister_ids.json'), 'utf-8');

test('architectureHref returns the provided Casals URL', () => {
	assert.equal(
		architectureHref('https://qic2k-baaaa-aaaae-agvga-cai.icp0.io'),
		'https://qic2k-baaaa-aaaae-agvga-cai.icp0.io'
	);
});

test('casalsFrontendUrl prefers the configured URL, else the live principal', () => {
	assert.equal(
		casalsFrontendUrl('nfs6d-saaaa-aaaae-qkjya-cai', 'https://casals.gos.earth'),
		'https://casals.gos.earth'
	);
	assert.equal(
		casalsFrontendUrl('nfs6d-saaaa-aaaae-qkjya-cai'),
		'https://nfs6d-saaaa-aaaae-qkjya-cai.icp0.io'
	);
	assert.equal(casalsFrontendUrl('', '  '), '');
	assert.equal(casalsFrontendUrl(''), '');
	assert.equal(casalsFrontendUrl(undefined), '');
});

test('empty casalsUrl does not navigate to a canister URL', () => {
	assert.equal(architectureHref(''), '');
	assert.equal(architectureHref('   '), '');
	assert.equal(architectureHref(undefined), '');
	assert.equal(architectureHref(null), '');
	assert.ok(!architectureHref('').includes('.icp0.io'));
	assert.ok(!architectureHref('').includes('-cai'));
});

test('RegistryHeader has no fdr7z fallback and no hardcoded canister URL', () => {
	assert.equal(headerSource.includes('fdr7z'), false);
	assert.equal(headerSource.includes('CASALS_FALLBACK'), false);
	assert.equal(headerSource.includes('.icp0.io'), false);
	assert.match(headerSource, /architectureHref\(casalsUrl\)/);
	assert.match(headerSource, /data-architecture-unavailable/);
	assert.match(headerSource, /\{#if architectureUrl\}/);
});

test('hamburger links to Launch a new realm and omits Marketplace', () => {
	const en = JSON.parse(readFileSync(join(here, 'i18n/locales/en.json'), 'utf-8'));
	assert.equal(en.controls.create_realm, 'Launch a new realm');
	assert.match(headerSource, /href="\/deploy-gos"/);
	assert.match(headerSource, /controls\.create_realm/);
	assert.equal(headerSource.includes('href="/create-realm"'), false);
	assert.equal(headerSource.includes('marketplaceUrl'), false);
	assert.equal(headerSource.includes('controls.marketplace'), false);
});

test('portal source and canister_ids no longer mention fdr7z', () => {
	// Only the negative check: which live id an environment runs is casals.json's
	// business, and pinning one here broke every time an environment was rebuilt.
	assert.equal(pageSource.includes('fdr7z'), false);
	assert.equal(idsSource.includes('fdr7z'), false);
});

test('Infrastructure link prefers casals_url, else the live registry principal', () => {
	assert.match(pageSource, /casalsFrontendUrl\(/);
	assert.match(pageSource, /registryRuntimeFlags/);
	assert.match(pageSource, /casals_url/);
	assert.equal(pageSource.includes('CANISTER_ID_CASALS_FRONTEND'), false);
	assert.equal(pageSource.includes("getCanisterId('casals_frontend')"), false);
});

test('frontend prebuild verifies committed declarations instead of running dfx', () => {
	// Declarations are committed under src/declarations, so the build needs no dfx.
	// Calling `dfx generate` here broke unattended deploys on hosts that wrap dfx.
	const pkg = JSON.parse(readFileSync(join(here, '../../package.json'), 'utf-8'));
	assert.equal((pkg.scripts?.prebuild || '').includes('dfx'), false);
	assert.match(pkg.scripts.prebuild, /check-declarations/);
});

test('an actor of the committed declarations keeps the root key of the agent it is given', async () => {
	// Only the portal's clients fetch one, and only on localhost.
	for (const canister of ['casals_backend', 'realm_installer', 'realm_registry_backend']) {
		const { createActor } = await import(`../../../declarations/${canister}/index.js`);
		let fetched = 0;
		createActor('aaaaa-aa', { agent: { fetchRootKey: async () => void (fetched += 1) } });
		assert.equal(fetched, 0, canister);
	}
});
