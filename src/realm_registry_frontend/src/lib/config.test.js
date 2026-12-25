import assert from 'node:assert/strict';
import test from 'node:test';
import {
	DEFAULT_GEISTER_API_ORIGIN,
	DEFAULT_GGG_MCP_ORIGIN,
	resolveBillingServiceUrl,
	resolveDeployServiceUrl,
	resolveGeisterApiOrigin,
	resolveGggMcpOrigin,
	resolveInternetIdentityUrl,
	resolvePortalBaseUrl
} from './config-resolvers.js';

test('resolveGeisterApiOrigin: a local network has no assistant service unless it names one', () => {
	assert.equal(resolveGeisterApiOrigin({}, { network: 'local' }, 'local'), '');
	assert.equal(resolveGeisterApiOrigin({}, undefined, 'local'), '');
	assert.equal(
		resolveGeisterApiOrigin({}, { network: 'local', geister_api_url: 'http://geister.localhost:8000/' }, 'local'),
		'http://geister.localhost:8000'
	);
});

test('resolveGeisterApiOrigin: every other deployment keeps the host it has always used', () => {
	for (const network of ['ic', 'production', 'staging', 'demo', 'test', '']) {
		assert.equal(resolveGeisterApiOrigin({}, { network }, network), DEFAULT_GEISTER_API_ORIGIN);
	}
	assert.equal(resolveGeisterApiOrigin({}, undefined, 'ic'), 'https://geister-api.realmsgos.dev');
});

test('resolveGeisterApiOrigin: a deployment can declare another host, or none with an empty one', () => {
	assert.equal(
		resolveGeisterApiOrigin({}, { geister_api_url: ' https://geister.example.test/ ' }, 'ic'),
		'https://geister.example.test'
	);
	assert.equal(resolveGeisterApiOrigin({}, { geister_api_url: '' }, 'ic'), '');
});

test('resolveGeisterApiOrigin: the VITE override wins, as for the other services', () => {
	assert.equal(
		resolveGeisterApiOrigin(
			{ VITE_GEISTER_API_ORIGIN: 'http://localhost:9000' },
			{ geister_api_url: 'https://geister.example.test' },
			'local'
		),
		'http://localhost:9000'
	);
});

test('resolveGggMcpOrigin: a deployment that names no ggg-mcp server keeps the one every deployment used', () => {
	assert.equal(resolveGggMcpOrigin({}, undefined), DEFAULT_GGG_MCP_ORIGIN);
	assert.equal(resolveGggMcpOrigin({}, { network: 'ic' }), 'https://geister-mcp.realmsgos.dev');
	assert.equal(resolveGggMcpOrigin({}, { ggg_mcp_url: ' ' }), DEFAULT_GGG_MCP_ORIGIN);
});

test('resolveGggMcpOrigin: a deployment names its own server in /canister_ids.js', () => {
	assert.equal(resolveGggMcpOrigin({}, { ggg_mcp_url: ' https://mcp.demo.gos.earth/ ' }), 'https://mcp.demo.gos.earth');
});

test('resolveGggMcpOrigin: the VITE override wins, as for the other services', () => {
	assert.equal(
		resolveGggMcpOrigin({ VITE_GEISTER_MCP_ORIGIN: 'http://localhost:5001' }, { ggg_mcp_url: 'https://mcp.demo.gos.earth' }),
		'http://localhost:5001'
	);
});

test('resolveInternetIdentityUrl is the mainnet one when the deployment names none', () => {
	assert.equal(resolveInternetIdentityUrl({}, undefined), 'https://identity.ic0.app/');
	assert.equal(resolveInternetIdentityUrl({}, { network: 'ic', internet_identity: ' ' }), 'https://identity.ic0.app/');
});

test('resolveInternetIdentityUrl takes the one the conductor wrote in /canister_ids.js', () => {
	const local = 'http://identity.localhost:8000';
	assert.equal(resolveInternetIdentityUrl({}, { network: 'local', internet_identity: local }), local);
});

test('resolveInternetIdentityUrl prefers the VITE override', () => {
	assert.equal(
		resolveInternetIdentityUrl(
			{ VITE_INTERNET_IDENTITY_URL: 'http://localhost:4943/?canisterId=ii' },
			{ internet_identity: 'http://identity.localhost:8000' }
		),
		'http://localhost:4943/?canisterId=ii'
	);
});

test('with no address configured there is no billing or deploy service', () => {
	assert.equal(resolveBillingServiceUrl({}, undefined), null);
	assert.equal(resolveDeployServiceUrl({}, undefined), null);
	assert.equal(resolveBillingServiceUrl({}, { domain: 'partner.example', services: {} }), null);
	assert.equal(resolveDeployServiceUrl({}, { domain: 'partner.example', services: {} }), null);
});

test('an empty address counts as none', () => {
	const empty = { VITE_BILLING_SERVICE_URL: '', VITE_DEPLOY_SERVICE_URL: '  ' };
	const emptyEnv = { domain: 'partner.example', services: { billing_url: '', deploy_url: ' ' } };
	assert.equal(resolveBillingServiceUrl(empty, undefined), null);
	assert.equal(resolveDeployServiceUrl(empty, undefined), null);
	assert.equal(resolveBillingServiceUrl(empty, emptyEnv), null);
	assert.equal(resolveDeployServiceUrl(empty, emptyEnv), null);
});

test('a configured address is the service, from the build or gaas-env', () => {
	assert.equal(
		resolveBillingServiceUrl({ VITE_BILLING_SERVICE_URL: ' https://pay.partner.example ' }, undefined),
		'https://pay.partner.example'
	);
	assert.equal(
		resolveDeployServiceUrl({ VITE_DEPLOY_SERVICE_URL: 'https://deploy.partner.example' }, undefined),
		'https://deploy.partner.example'
	);
	const env = {
		domain: 'partner.example',
		services: { billing_url: 'https://pay.partner.example', deploy_url: 'https://deploy.partner.example' },
	};
	assert.equal(resolveBillingServiceUrl({ VITE_BILLING_SERVICE_URL: '' }, env), 'https://pay.partner.example');
	assert.equal(resolveDeployServiceUrl({}, env), 'https://deploy.partner.example');
});

test('resolveBillingServiceUrl returns null when gaas-env omits billing_url', () => {
	assert.equal(
		resolveBillingServiceUrl({}, { domain: 'partner.example', network: 'test' }),
		null
	);
});

test('resolveBillingServiceUrl prefers VITE override', () => {
	assert.equal(
		resolveBillingServiceUrl(
			{ VITE_BILLING_SERVICE_URL: 'https://billing.override.test' },
			{ domain: 'partner.example', services: { billing_url: 'https://billing.example.test' } }
		),
		'https://billing.override.test'
	);
});

test('resolveDeployServiceUrl returns null when gaas-env omits deploy_url', () => {
	assert.equal(
		resolveDeployServiceUrl({}, { domain: 'partner.example', network: 'test' }),
		null
	);
});

test('resolvePortalBaseUrl takes the conductor-written portal_url first', () => {
	assert.equal(
		resolvePortalBaseUrl({}, { domain: 'partner.example' }, { portal_url: 'https://gos.earth/' }),
		'https://gos.earth'
	);
});

test('resolvePortalBaseUrl falls back to the gaas-env domain origin', () => {
	assert.equal(
		resolvePortalBaseUrl({}, { domain: 'partner.example', network: 'test' }, {}),
		'https://partner.example'
	);
});

test('resolvePortalBaseUrl is empty when this deployment declares no portal', () => {
	assert.equal(resolvePortalBaseUrl({}, undefined, {}), '');
	assert.equal(resolvePortalBaseUrl({}, undefined, undefined), '');
});

test('the test build signs nobody in from a link while the runtime flags have not loaded', async () => {
	const { iiBypassFrom } = await import('./test-mode-bypass.js');
	assert.equal(iiBypassFrom(false, false, false), false, 'flags not loaded, no build setting: no bypass');
	assert.equal(iiBypassFrom(false, true, false), false, 'a flag that did not load does not count');
	assert.equal(iiBypassFrom(false, false, true), true, 'a build made for it');
	assert.equal(iiBypassFrom(true, true, false), true);
	assert.equal(iiBypassFrom(true, false, true), false, 'loaded flags decide');
});
