import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { LOCAL_SOURCES, cspAdditions, serviceOrigins, withSources } from './write-csp-sources.js';

const ASSETS = readFileSync(new URL('../static/.ic-assets.json5', import.meta.url), 'utf8');
const directive = (assets, name) => assets.match(new RegExp(`(?<=[;"])${name} [^;"]*`))[0].split(' ');
const built = (origins, variant) => withSources(ASSETS, cspAdditions(origins, variant));

test('the portal names no billing or deploy host of its own, and no localhost', () => {
	for (const host of ['billing.realmsgos.dev', 'deploy.realmsgos.dev', 'management.realmsgos.dev', 'localhost', '127.0.0.1']) {
		assert.ok(!ASSETS.includes(host), host);
	}
});

test('a production build that names no service adds nothing', () => {
	assert.deepEqual(serviceOrigins({}, undefined), []);
	assert.deepEqual(serviceOrigins({ VITE_BILLING_SERVICE_URL: '' }, { domain: 'x', services: { billing_url: ' ' } }), []);
	assert.equal(built([], 'production'), ASSETS);
});

test('a configured service is added to connect-src, as its origin', () => {
	const origins = serviceOrigins(
		{ VITE_BILLING_SERVICE_URL: 'https://pay.partner.example/api/' },
		{ domain: 'x', services: { deploy_url: 'https://deploy.partner.example' } }
	);
	assert.deepEqual(origins, ['https://deploy.partner.example', 'https://pay.partner.example']);
	const sources = directive(built(origins, 'production'), 'connect-src');
	assert.deepEqual(sources, [...directive(ASSETS, 'connect-src'), ...origins]);
});

test('a test build, the one local stacks run, also reaches this machine', () => {
	const assets = built([], 'test');
	for (const [name, sources] of Object.entries(LOCAL_SOURCES)) {
		assert.deepEqual(directive(assets, name), [...directive(ASSETS, name), ...sources], name);
	}
	assert.ok(!built(['https://pay.partner.example'], 'production').includes('localhost'));
});

test('a malformed configured address fails the build', () => {
	assert.throws(() => serviceOrigins({ VITE_BILLING_SERVICE_URL: 'not a url' }, undefined));
});
