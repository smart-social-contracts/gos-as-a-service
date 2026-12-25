import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { followRedirect, isFollowableRedirect } from './consent-redirect.js';

const here = dirname(fileURLToPath(import.meta.url));

test("the consent page follows a web page or a listener on the member's own machine", () => {
	for (const address of [
		'https://claude.ai/api/mcp/auth_callback?code=abc&state=xyz',
		'https://chatgpt.com/connector_platform_oauth_redirect?error=access_denied',
		'http://127.0.0.1:33418/callback?code=abc',
		'http://[::1]:8080/cb?code=abc',
		'http://localhost:6274/oauth/callback?code=abc',
		'HTTPS://Example.COM/cb',
	]) {
		assert.equal(isFollowableRedirect(address), true, address);
	}
});

test('the consent page follows no other address', () => {
	for (const address of [
		'javascript:alert(document.domain)',
		'javascript://evil.example/%0aalert(1)',
		' javascript:alert(1)',
		'JaVaScRiPt:alert(1)',
		'data:text/html,<script>alert(1)</script>',
		'blob:https://gos.earth/1234',
		'file:///etc/passwd',
		'vbscript:msgbox(1)',
		'cursor://anysphere.cursor-retrieval/oauth/callback?code=abc',
		'myapp://callback?code=abc',
		'http://evil.example/cb?code=abc',
		'http://127.0.0.1.evil.example/cb',
		'http://localhost.evil.example/cb',
		'https://user:pass@claude.ai/cb',
		'https://user@claude.ai/cb',
		'https://claude.ai/cb#code=abc',
		'https://claude.ai/cb#',
		'/connect/done',
		'',
		undefined,
		null,
		{ toString: () => 'https://claude.ai/' },
	]) {
		assert.equal(isFollowableRedirect(address), false, String(address));
	}
});

test('followRedirect goes only where it may', () => {
	const went = [];
	const location = { assign: (url) => went.push(url) };
	assert.equal(followRedirect('javascript:alert(1)', location), false);
	assert.equal(followRedirect('https://claude.ai/cb?code=abc', location), true);
	assert.deepEqual(went, ['https://claude.ai/cb?code=abc']);
});

test('the consent page leaves only through followRedirect', () => {
	const page = readFileSync(join(here, '../routes/connect/authorize/+page.svelte'), 'utf-8');
	assert.match(page, /followRedirect\(data\.redirect_to, window\.location, info\?\.redirect_uri_host\)/);
	assert.doesNotMatch(page, /location\.(href\s*=|assign|replace)/);
});

test('the consent page goes only to the host it showed', async () => {
	const { followRedirect } = await import('./consent-redirect.js');
	const went = [];
	const location = { assign: (u) => went.push(u) };
	assert.equal(followRedirect('https://claude.ai/api/mcp/callback?code=x', location, 'claude.ai'), true);
	assert.equal(followRedirect('https://evil.example/cb?code=x', location, 'claude.ai'), false);
	assert.equal(followRedirect('http://127.0.0.1:33418/cb', location, '127.0.0.1:33418'), true);
	assert.equal(followRedirect('http://127.0.0.1:9999/cb', location, '127.0.0.1:33418'), false);
	assert.equal(followRedirect('https://Claude.AI/cb', location, 'claude.ai'), true);
	assert.deepEqual(went, ['https://claude.ai/api/mcp/callback?code=x', 'http://127.0.0.1:33418/cb', 'https://Claude.AI/cb']);
});
