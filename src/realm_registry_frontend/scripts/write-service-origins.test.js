import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { serviceOrigins, withConnectOrigins } from './write-service-origins.js';

const ASSETS = readFileSync(new URL('../static/.ic-assets.json5', import.meta.url), 'utf8');
const connectSrc = (assets) => assets.match(/connect-src [^;"]*/)[0].split(' ');

test('the portal names no billing or deploy host of its own', () => {
	for (const host of ['billing.realmsgos.dev', 'deploy.realmsgos.dev', 'management.realmsgos.dev']) {
		assert.ok(!ASSETS.includes(host), host);
	}
});

test('a build that names no service adds no origin', () => {
	assert.deepEqual(serviceOrigins({}, undefined), []);
	assert.deepEqual(serviceOrigins({ VITE_BILLING_SERVICE_URL: '' }, { domain: 'x', services: { billing_url: ' ' } }), []);
	assert.equal(withConnectOrigins(ASSETS, []), ASSETS);
});

test('a configured service is added to connect-src, as its origin', () => {
	const origins = serviceOrigins(
		{ VITE_BILLING_SERVICE_URL: 'https://pay.partner.example/api/' },
		{ domain: 'x', services: { deploy_url: 'https://deploy.partner.example' } }
	);
	assert.deepEqual(origins, ['https://deploy.partner.example', 'https://pay.partner.example']);
	const sources = connectSrc(withConnectOrigins(ASSETS, origins));
	assert.ok(sources.includes('https://pay.partner.example') && sources.includes('https://deploy.partner.example'));
	assert.deepEqual(sources.slice(0, -2), connectSrc(ASSETS));
});

test('a malformed configured address fails the build', () => {
	assert.throws(() => serviceOrigins({ VITE_BILLING_SERVICE_URL: 'not a url' }, undefined));
});
