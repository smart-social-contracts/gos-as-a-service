import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { DEFAULT_TOKEN_TTL_DAYS, tokenTtlDays } from './token-ttl.js';

test('a pairing token lasts 30 days unless fewer or more are asked for', () => {
	assert.equal(DEFAULT_TOKEN_TTL_DAYS, 30);
	assert.equal(tokenTtlDays(''), 30);
	assert.equal(tokenTtlDays('0'), 30);
	assert.equal(tokenTtlDays('-5'), 30);
	assert.equal(tokenTtlDays('abc'), 30);
	assert.equal(tokenTtlDays('7'), 7);
	assert.equal(tokenTtlDays(90), 90);
	assert.equal(tokenTtlDays('400'), 365);
});

test('the form always sends an end, starting from 30 days', () => {
	const src = readFileSync(new URL('./components/ConnectClaude.svelte', import.meta.url), 'utf8');
	assert.match(src, /body\.ttl_days = tokenTtlDays\(ttlDays\)/);
	assert.match(src, /let ttlDays = String\(DEFAULT_TOKEN_TTL_DAYS\)/);
	assert.doesNotMatch(src, /placeholder="∞"/);
});
