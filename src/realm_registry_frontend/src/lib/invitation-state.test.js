import assert from 'node:assert/strict';
import test from 'node:test';
import { awaitingInvitation, loadInvitationState, normalizeInvitationCode } from './invitation-state.js';

const PRINCIPAL = 'kpbof-gom7k-b4gsj-sfmka-fvbac-y72nv-sb7f2-b4v4e-4557j-erlzq-2qe';

/** The public actor (the mode) and the signed one (activation), with the registry's real replies. */
function fakeRegistry({ mode = 'enabled', activation = { Err: 'not_activated' }, fail = false } = {}) {
	const asked = [];
	const publicActor = {
		get_invitation_mode: async () => {
			if (fail) throw new Error('registry down');
			return { Ok: mode };
		},
	};
	const getSigned = async () => ({
		is_principal_activated: async (principal) => {
			asked.push(principal);
			return activation;
		},
	});
	return { publicActor, getSigned, asked };
}

async function load(fake, principal = PRINCIPAL, bypass = false) {
	return loadInvitationState(fake.publicActor, fake.getSigned, principal, bypass);
}

function quietly(fn) {
	const original = console.error;
	console.error = () => {};
	return fn().finally(() => {
		console.error = original;
	});
}

test('only a signed-in user the registry calls not activated awaits an invitation', () => {
	assert.equal(awaitingInvitation({ invitationMode: true, signedIn: true, activated: false }), true);
	// activated: hidden once the code is redeemed
	assert.equal(awaitingInvitation({ invitationMode: true, signedIn: true, activated: true }), false);
	// not known yet: no invitation prompt
	assert.equal(awaitingInvitation({ invitationMode: true, signedIn: true, activated: null }), false);
	// signed out: the landing notice and sign-in gate cover them, not the signed-in prompts
	assert.equal(awaitingInvitation({ invitationMode: true, signedIn: false, activated: false }), false);
	// mode off: nobody needs an invitation
	assert.equal(awaitingInvitation({ invitationMode: false, signedIn: true, activated: false }), false);
	assert.equal(awaitingInvitation(), false);
});

test('invitation mode off: everyone counts as activated, and nobody is asked', async () => {
	const fake = fakeRegistry({ mode: 'disabled' });
	assert.deepEqual(await load(fake), { invitationMode: false, activated: true, unreadable: false });
	assert.deepEqual(fake.asked, []);
});

test('invitation mode on: activation comes from the registry, asked as the signed-in user', async () => {
	const pending = fakeRegistry();
	assert.deepEqual(await load(pending), { invitationMode: true, activated: false, unreadable: false });
	assert.deepEqual(pending.asked, [PRINCIPAL]);

	const done = fakeRegistry({ activation: { Ok: 'activated' } });
	assert.deepEqual(await load(done), { invitationMode: true, activated: true, unreadable: false });

	const open = fakeRegistry({ activation: { Ok: 'open' } });
	assert.deepEqual(await load(open), { invitationMode: true, activated: true, unreadable: false });
});

test('signed out in invitation mode: not activated, and nothing is asked', async () => {
	const fake = fakeRegistry();
	assert.deepEqual(await load(fake, null), { invitationMode: true, activated: false, unreadable: false });
	assert.deepEqual(fake.asked, []);
});

test('test-mode II bypass turns the gate off', async () => {
	assert.deepEqual(await load(fakeRegistry(), PRINCIPAL, true), { invitationMode: false, activated: true, unreadable: false });
});

test('a refused activation read is unreadable, and locks nobody out', async () => {
	const refused = fakeRegistry({ activation: { Err: 'Only the principal itself or a controller may ask' } });
	await quietly(async () => {
		assert.deepEqual(await load(refused), { invitationMode: true, activated: true, unreadable: true });
	});
});

test('an unreadable registry never locks the user out of the page', async () => {
	await quietly(async () => {
		assert.deepEqual(await load(fakeRegistry({ fail: true })), { invitationMode: false, activated: true, unreadable: true });
		const broken = fakeRegistry();
		broken.getSigned = async () => {
			throw new Error('Not authenticated');
		};
		assert.deepEqual(await load(broken), { invitationMode: true, activated: true, unreadable: true });
	});
});

test('a code is sent trimmed and in upper case, as invite.py issues it', () => {
	assert.equal(normalizeInvitationCode('  a1b2c3  '), 'A1B2C3');
	assert.equal(normalizeInvitationCode('A1B2C3'), 'A1B2C3');
	assert.equal(normalizeInvitationCode(undefined), '');
});
