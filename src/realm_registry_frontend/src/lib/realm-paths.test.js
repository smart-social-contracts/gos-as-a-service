import assert from 'node:assert/strict';
import test from 'node:test';
import { isCanisterId, realmSubPath, sameOriginReturn } from './realm-paths.js';

test('a path a realm sends stays under its own /r/<slug>/', () => {
	assert.equal(realmSubPath('agora', '/proposals/3?x=1#v'), '/r/agora/proposals/3?x=1#v');
	assert.equal(realmSubPath('agora', 'members'), '/r/agora/members');
	for (const away of ['/../admin', '/../../my-dashboard', '/./../other-realm/join', '/..\\..\\admin', '/%2e%2e/admin', '//evil.example/x']) {
		const p = realmSubPath('agora', away);
		assert.ok(p === '/r/agora' || p.startsWith('/r/agora/'), `${away} → ${p}`);
	}
	assert.equal(realmSubPath('agora', '/../admin'), '/r/agora');
	assert.equal(realmSubPath('agora', undefined), '/r/agora');
	assert.equal(realmSubPath('agora', { path: '/x' }), '/r/agora');
});

test('after signing in, only a page of the portal itself', () => {
	const origin = 'https://gos.earth';
	assert.equal(sameOriginReturn('/r/agora/members', origin), '/r/agora/members');
	assert.equal(sameOriginReturn('//evil.example/x', origin), '/');
	assert.equal(sameOriginReturn('/\\evil.example', origin), '/');
	assert.equal(new URL(sameOriginReturn('https://evil.example/', origin), origin).origin, origin);
	assert.equal(sameOriginReturn('my-dashboard', origin), '/my-dashboard');
	assert.equal(sameOriginReturn(null, origin), '/');
	for (const input of ['/.//evil.example/x', '/a/..//evil.example/x', '/%2e//evil.example', './/evil.example',
		'//evil.example/x', '/\\evil.example', 'https://evil.example/', '/r/agora/members', 'my-dashboard']) {
		const result = sameOriginReturn(input, origin);
		assert.equal(new URL(result, origin).origin, origin, `${input} → ${result}`);
		assert.ok(!result.startsWith('//'), `${input} → ${result}`);
	}
});

test('a frontend canister id is a canister\'s principal', () => {
	assert.equal(isCanisterId('bkyz2-fmaaa-aaaaa-qaaaq-cai'), true);
	assert.equal(isCanisterId('ryjl3-tyaaa-aaaaa-aaaba-cai'), true);
	assert.equal(isCanisterId('bkyz2-fmaaa-aaaaa-qaaaq-caj'), false, 'checksum');
	assert.equal(isCanisterId('evil.example/x'), false);
	assert.equal(isCanisterId('bkyz2-fmaaa-aaaaa-qaaaq-cai.evil'), false);
	assert.equal(isCanisterId('2vxsx-fae'), false, 'anonymous');
	assert.equal(isCanisterId('aaaaa-aa'), false, 'management canister');
	assert.equal(isCanisterId('2eqns-rmzes-7npxw-dxpw2-qdy2s-mw6ix-svdo2-oya7o-a6ldc-sqgwh-bqe'), false, "a person's key");
});
