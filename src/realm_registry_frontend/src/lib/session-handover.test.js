import assert from 'node:assert/strict';
import test from 'node:test';
import { createQuarterVerifier } from './delegation-targets.js';
import { createSessionHandover } from './session-handover.js';

const KEY = [1, 2, 3];
const QUARTERS = ['q1', 'q2', 'q3', 'q4'];

const portals = [];

/** A portal with a real verifier over made-up quarters; `answer(id)` lets one quarter reply. */
function portal({ signedIn = true, sign, ...options } = {}) {
	const posted = [];
	const open = new Map();
	const state = { signedIn, posted, verifiers: 0 };
	const fetchCapital = (id) => new Promise((resolve) => open.set(id, () => resolve('realm')));
	state.answer = async (...ids) => {
		for (const id of ids) {
			open.get(id)?.();
			open.delete(id);
		}
		await settle();
	};
	state.handover = createSessionHandover({
		getIdentity: async () => (state.signedIn ? { name: 'visitor' } : null),
		createVerifier: () => {
			state.verifiers++;
			return createQuarterVerifier('realm', [], {
				fetchQuarterIds: async () => QUARTERS,
				fetchCapital,
				askers: { ask: fetchCapital, close: () => {} },
				memory: { ids: () => [], add: () => {} }
			});
		},
		sign: sign ?? (async (identity, targets, key) => ({ delegationChain: { targets, key: [...key] }, expiresAt: 7 })),
		post: (message) => posted.push(message),
		everyMs: 0,
		retryMs: 0,
		...options
	});
	state.end = () => {
		state.handover.forget();
		for (const reply of open.values()) reply();
	};
	portals.push(state);
	state.targets = () => posted.filter((m) => m.type === 'auth:delegation').map((m) => m.payload.delegation.targets);
	return state;
}

async function settle() {
	for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));
}

test.beforeEach((t) => {
	t.mock.method(console, 'warn', () => {});
	t.mock.method(console, 'error', () => {});
});
test.afterEach(() => portals.splice(0).forEach((p) => p.end()));

test('a staged realm gets its capital and its quarter at once, and the rest as it is verified', async () => {
	const p = portal();
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true, quarter: 'q3' });
	await settle();
	assert.deepEqual(p.targets(), [], 'nothing before the quarter is verified');
	await p.answer('q3');
	assert.deepEqual(p.targets(), [['realm', 'q3']]);
	assert.deepEqual(p.posted[0].payload.quarters, { ready: ['q3'], checked: 1, total: 4, done: false });
	assert.equal(p.posted[0].payload.backendCanisterId, 'realm');
	assert.equal(p.posted[0].payload.expiresAt, 7);
	await p.answer('q1');
	assert.deepEqual(p.targets().at(-1), ['realm', 'q1', 'q3']);
	await p.answer('q2', 'q4');
	assert.deepEqual(p.targets().at(-1), ['realm', ...QUARTERS]);
	assert.deepEqual(p.posted.at(-1).payload.quarters, { ready: QUARTERS, checked: 4, total: 4, done: true });
	p.targets().reduce((before, now) => {
		assert.ok(before.every((id) => now.includes(id)), 'no delegation is narrower than the one before');
		return now;
	});
});

test('a staged realm that does not know the quarter gets its capital at once', async () => {
	const p = portal();
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	await settle();
	assert.deepEqual(p.targets(), [['realm']]);
	assert.equal(p.posted[0].payload.quarters.done, false);
});

test('an older realm gets one delegation, when every quarter was asked', async () => {
	const p = portal();
	void p.handover.request({ sessionPublicKeyDer: KEY });
	await settle();
	await p.answer('q1', 'q2', 'q3');
	assert.deepEqual(p.targets(), []);
	await p.answer('q4');
	assert.deepEqual(p.targets(), [['realm', ...QUARTERS]]);
	assert.equal(p.posted[0].payload.quarters.done, true);
});

test('a quarter named while the others are being verified goes first', async () => {
	const p = portal();
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	await settle();
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true, quarter: 'q4' });
	await settle();
	await p.answer('q4');
	assert.deepEqual(p.targets().at(-1), ['realm', 'q4']);
	assert.equal(p.verifiers, 1, 'one verifier, so no quarter is asked twice');
});

test('a new session key takes over while the quarters are being verified', async () => {
	const p = portal();
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	await settle();
	void p.handover.request({ sessionPublicKeyDer: [9], staged: true });
	await settle();
	const before = p.posted.length;
	await p.answer(...QUARTERS);
	const later = p.posted.slice(before);
	assert.ok(later.length > 0);
	assert.ok(later.every((m) => m.payload.delegation.key[0] === 9));
});

test('nothing is delivered after the visitor signed out', async () => {
	const p = portal();
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	await settle();
	const before = p.posted.length;
	p.handover.forget();
	await p.answer(...QUARTERS);
	await p.handover.resend();
	assert.equal(p.posted.length, before);
	assert.equal(console.error.mock.callCount(), 0);
});

test('signing out while a delegation is being signed drops it', async () => {
	let finish;
	const p = portal({ sign: () => new Promise((resolve) => (finish = () => resolve({ delegationChain: {}, expiresAt: 1 }))) });
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	await settle();
	p.handover.forget();
	finish();
	await settle();
	assert.deepEqual(p.posted, []);
});

test('a delegation signed slowly does not land after a wider one', async () => {
	let first = true;
	const p = portal({
		sign: async (identity, targets) => {
			const slow = first;
			first = false;
			if (slow) await new Promise((r) => setTimeout(r, 20));
			return { delegationChain: { targets }, expiresAt: 1 };
		}
	});
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	await settle();
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true, quarter: 'q1' });
	await settle();
	await p.answer('q1');
	await new Promise((r) => setTimeout(r, 40));
	assert.deepEqual(p.targets()[0], ['realm']);
	assert.deepEqual(p.targets().at(-1), ['realm', 'q1']);
});

test('without a portal session the realm is told to wait, and gets it after sign-in', async () => {
	const needsLogin = [];
	const p = portal({ signedIn: false, onAuthState: (needs) => needsLogin.push(needs) });
	await p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	assert.equal(p.posted[0].type, 'auth:pending');
	assert.deepEqual(needsLogin, []);
	await p.handover.request({ sessionPublicKeyDer: KEY, staged: true, interactive: true });
	assert.deepEqual(needsLogin, [true]);
	p.signedIn = true;
	await p.handover.resend();
	assert.deepEqual(p.targets(), [['realm']]);
	assert.deepEqual(needsLogin, [true, false]);
});

test('signing is tried twice, then the realm is told', async () => {
	let calls = 0;
	const once = portal({
		sign: async (identity, targets) => {
			if (++calls === 1) throw new Error('network changed');
			return { delegationChain: { targets }, expiresAt: 1 };
		}
	});
	await once.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	assert.deepEqual(once.targets()[0], ['realm']);
	const never = portal({ sign: async () => Promise.reject(new Error('no key')) });
	await never.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	assert.deepEqual(never.posted, [{ type: 'auth:error', error: 'no key' }]);
});

/** An @icp-sdk/auth v11 identity: its own delegation is replaced when `refresh` mints a new one. */
function rotatingIdentity(log) {
	let current = { minted: 1 };
	return {
		mint() {
			current = { minted: current.minted + 1 };
		},
		refresh: async () => log.push('refresh'),
		getDelegation: () => current
	};
}

test('each delivery refreshes the portal delegation first, and remembers the one it extends', async () => {
	const log = [];
	const identity = rotatingIdentity(log);
	const p = portal({
		getIdentity: async () => identity,
		sign: async (id, targets, key) => {
			log.push(`sign ${id.getDelegation().minted}`);
			return { delegationChain: { targets, key: [...key] }, expiresAt: 7 };
		}
	});
	assert.equal(p.handover.wanted(), false);
	assert.equal(p.handover.deliveredFrom(), null);
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	assert.equal(p.handover.wanted(), true);
	await settle();
	assert.deepEqual(log, ['refresh', 'sign 1']);
	assert.equal(p.handover.deliveredFrom(), identity.getDelegation());

	// The portal's own was replaced: what was delivered extends the old one until the host resends.
	identity.mint();
	assert.notEqual(p.handover.deliveredFrom(), identity.getDelegation());
	await p.handover.resend();
	await settle();
	assert.equal(log.at(-1), 'sign 2');
	assert.equal(p.handover.deliveredFrom(), identity.getDelegation());
});

test('signing out forgets the session key and the delegation delivered', async () => {
	const identity = rotatingIdentity([]);
	const p = portal({ getIdentity: async () => identity });
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	await settle();
	assert.notEqual(p.handover.deliveredFrom(), null);
	p.handover.forget();
	assert.equal(p.handover.wanted(), false);
	assert.equal(p.handover.deliveredFrom(), null);
});

test('a delivery is dropped when the visitor signs out while the portal delegation refreshes', async () => {
	let refreshed;
	const identity = { refresh: () => new Promise((resolve) => (refreshed = resolve)), getDelegation: () => ({}) };
	const p = portal({ getIdentity: async () => identity });
	void p.handover.request({ sessionPublicKeyDer: KEY, staged: true });
	await settle();
	p.handover.forget();
	refreshed();
	await settle();
	assert.deepEqual(p.targets(), []);
	assert.equal(p.handover.deliveredFrom(), null);
});
