import assert from 'node:assert/strict';
import test from 'node:test';
import { realmIframeQuery } from './realm-iframe-query.js';

test('an address with no query gives the portal parameters alone, as before', () => {
	assert.equal(realmIframeQuery('valencia'), 'portal=1&slug=valencia&shell=2');
	assert.equal(realmIframeQuery('valencia', ''), 'portal=1&slug=valencia&shell=2');
});

test("an invitation link's quarter and code reach the realm's join page", () => {
	const q = new URLSearchParams(realmIframeQuery('valencia', '?quarter=glxqs-ciaaa-aaaao-bbv2q-cai&invite=AB12'));
	assert.equal(q.get('quarter'), 'glxqs-ciaaa-aaaao-bbv2q-cai');
	assert.equal(q.get('invite'), 'AB12');
	assert.equal(q.get('portal'), '1');
});

test("the portal's own parameters cannot be set from the address", () => {
	const q = new URLSearchParams(realmIframeQuery('valencia', '?portal=0&slug=other&shell=1&quarter=x'));
	assert.deepEqual(q.getAll('portal'), ['1']);
	assert.deepEqual(q.getAll('slug'), ['valencia']);
	assert.deepEqual(q.getAll('shell'), ['2']);
	assert.equal(q.get('quarter'), 'x');
});
