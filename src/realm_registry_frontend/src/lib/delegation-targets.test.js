import assert from 'node:assert/strict';
import test from 'node:test';
import { createQuarterVerifier, VERIFIED_FOR_MS, verifiedMemory } from './delegation-targets.js';

const platform = ['registry-id', 'installer-id'];
const noMemory = { ids: () => [], add: () => {} };

/** Each canister's own claim about its capital; '' is a canister that reports none. */
function verifier(backend, reported, capitals, options = {}) {
	const fetchCapital = options.fetchCapital ?? (async (id) => capitals[id] ?? '');
	return createQuarterVerifier(backend, platform, {
		fetchQuarterIds: async () => reported,
		fetchCapital,
		askers: { ask: fetchCapital, close: () => {} },
		timeoutMs: 50,
		memory: noMemory,
		...options
	});
}

async function resolve(...args) {
	const v = verifier(...args);
	await v.first();
	await v.rest();
	return v.targets();
}

test.beforeEach((t) => t.mock.method(console, 'warn', () => {}));

test('delegates to the backend and the quarters that name it as their capital', async () => {
	const targets = await resolve('realm', ['q1', 'q2', 'q1'], { q1: 'realm', q2: 'realm' });
	assert.deepEqual(targets, ['realm', 'q1', 'q2']);
});

test('delegates to the backend alone when the realm reports no quarters', async () => {
	assert.deepEqual(await resolve('realm', [], {}), ['realm']);
});

test("drops another realm's backend, which reports no capital", async () => {
	assert.deepEqual(await resolve('realm', ['other-realm'], {}), ['realm']);
});

test('drops a quarter of another federation', async () => {
	assert.deepEqual(await resolve('realm', ['q9'], { q9: 'other-realm' }), ['realm']);
});

test('drops platform canisters without asking them', async () => {
	const asked = [];
	const targets = await resolve('realm', ['registry-id', 'q1'], { q1: 'realm' }, {
		fetchCapital: async (id) => {
			asked.push(id);
			return 'realm';
		}
	});
	assert.deepEqual(targets, ['realm', 'q1']);
	assert.deepEqual(asked, ['q1']);
});

test('checks at most 500 reported quarters', async () => {
	const reported = Array.from({ length: 501 }, (_, i) => `q${i}`);
	const asked = [];
	const targets = await resolve('realm', reported, {}, {
		fetchCapital: async (id) => {
			asked.push(id);
			return 'realm';
		}
	});
	assert.equal(asked.length, 500);
	assert.equal(targets.length, 501);
	assert.ok(!targets.includes('q500'));
});

test('refuses a platform canister recorded as the backend', () => {
	assert.throws(() => verifier('installer-id', [], {}), /platform canister installer-id/);
});

test('drops a quarter that fails or does not answer in time, keeping the others', async () => {
	const targets = await resolve('realm', ['broken', 'slow', 'q1'], { q1: 'realm' }, {
		fetchCapital: (id) => {
			if (id === 'broken') return Promise.reject(new Error('IC0301'));
			if (id === 'slow') return new Promise(() => {});
			return Promise.resolve('realm');
		}
	});
	assert.deepEqual(targets, ['realm', 'q1']);
});

test('delegates to the backend alone when the realm cannot list its quarters', async () => {
	const failing = await resolve('realm', [], {}, { fetchQuarterIds: () => Promise.reject(new Error('down')) });
	const hanging = await resolve('realm', [], {}, { fetchQuarterIds: () => new Promise(() => {}) });
	assert.deepEqual(failing, ['realm']);
	assert.deepEqual(hanging, ['realm']);
});

test('the quarter the visitor needs is ready before the others are asked', async () => {
	const asked = [];
	const v = verifier('realm', ['q1', 'q2', 'q3'], {}, {
		fetchCapital: async (id) => {
			asked.push(id);
			return 'realm';
		}
	});
	assert.deepEqual(await v.first('q3'), ['realm', 'q3']);
	assert.deepEqual(asked, ['q3']);
	assert.deepEqual(v.progress(), { ready: ['q3'], checked: 1, total: 3, done: false });
	await v.rest();
	assert.deepEqual(asked, ['q3', 'q1', 'q2']);
	assert.deepEqual(v.progress(), { ready: ['q1', 'q2', 'q3'], checked: 3, total: 3, done: true });
});

test('a quarter the visitor names while the sweep waits for it gets its own question, and a second one', async () => {
	let asked = 0;
	const v = verifier('realm', ['q1', 'q2'], {}, {
		timeoutMs: 5000,
		askers: { ask: () => new Promise(() => {}), close: () => {} }, // the sweep hangs on both
		fetchCapital: async () => (++asked === 1 ? '' : 'realm') // the first reply is lost
	});
	await v.first();
	void v.rest();
	await new Promise((r) => setTimeout(r, 5));
	await v.first('q2');
	assert.deepEqual(v.targets(), ['realm', 'q2']);
	assert.equal(asked, 2);
	assert.equal(v.progress().done, false, 'the sweep goes on');
	v.stop();
});

test('a quarter already listed does not wait for the list to be read again, and a new one does', async () => {
	const lists = [['q1', 'q2'], ['q1', 'q2', 'q3']];
	let release = () => {};
	const v = verifier('realm', [], { q2: 'realm', q3: 'realm' }, {
		timeoutMs: 5000,
		fetchQuarterIds: async () => {
			if (lists.length === 1) await new Promise((r) => (release = r));
			return lists.shift();
		}
	});
	await v.first();
	await v.first('q2');
	assert.deepEqual(v.targets(), ['realm', 'q2']);
	const added = v.first('q3');
	const sweep = v.rest();
	release();
	await Promise.all([added, sweep]);
	assert.deepEqual(v.targets(), ['realm', 'q2', 'q3'], 'the sweep waits for the new list');
	v.stop();
});

test('a quarter named by the visitor gets no exception', async () => {
	const asked = [];
	const options = {
		fetchCapital: async (id) => {
			asked.push(id);
			return id === 'stranger' ? 'other-realm' : 'realm';
		}
	};
	// Another realm's quarter, a platform canister, and one the realm does not list as its own.
	for (const id of ['stranger', 'registry-id', 'unlisted']) {
		const v = verifier('realm', ['stranger', 'q1'], {}, options);
		assert.deepEqual(await v.first(id), ['realm'], id);
		assert.ok(!v.targets().includes(id));
	}
	assert.ok(!asked.includes('registry-id'));
});

test('a quarter that did not confirm is asked once more, not more', async () => {
	const asked = {};
	const v = verifier('realm', ['flaky', 'gone'], {}, {
		fetchCapital: async (id) => {
			asked[id] = (asked[id] || 0) + 1;
			return id === 'flaky' && asked[id] === 2 ? 'realm' : '';
		}
	});
	await v.first();
	await v.rest();
	assert.deepEqual(v.targets(), ['realm', 'flaky']);
	assert.deepEqual(asked, { flaky: 2, gone: 2 });
	assert.deepEqual(v.progress(), { ready: ['flaky'], checked: 2, total: 2, done: true });
});

test('a few quarters are asked at a time', async () => {
	let open = 0;
	let most = 0;
	await resolve('realm', Array.from({ length: 40 }, (_, i) => `q${i}`), {}, {
		fetchCapital: async () => {
			most = Math.max(most, ++open);
			await new Promise((r) => setTimeout(r, 1));
			open--;
			return 'realm';
		}
	});
	assert.equal(most, 8);
});

test('stop ends the sweep', async () => {
	const asked = [];
	const v = verifier('realm', Array.from({ length: 40 }, (_, i) => `q${i}`), {}, {
		fetchCapital: async (id) => {
			asked.push(id);
			v.stop();
			return 'realm';
		}
	});
	await v.first();
	await v.rest();
	assert.ok(asked.length <= 8, `${asked.length} asked`);
	assert.equal(v.progress().done, false);
});

function storage() {
	const items = new Map();
	return { getItem: (k) => items.get(k) ?? null, setItem: (k, v) => void items.set(k, v), items };
}

test('a verified quarter is not asked again for a day, while the realm still lists it', async () => {
	const saved = storage();
	let at = 1_000_000;
	const memory = () => verifiedMemory('realm', { storage: saved, now: () => at });
	const asked = [];
	const options = {
		fetchCapital: async (id) => {
			asked.push(id);
			return id === 'bad' ? 'other' : 'realm';
		}
	};
	const first = verifier('realm', ['q1', 'q2', 'bad'], {}, { ...options, memory: memory() });
	await first.first();
	await first.rest();

	asked.length = 0;
	const second = verifier('realm', ['q1', 'bad'], {}, { ...options, memory: memory() });
	assert.deepEqual(await second.first(), ['realm', 'q1'], 'q2 left the realm: remembered, but not a target');
	await second.rest();
	assert.deepEqual([...new Set(asked)], ['bad'], 'only a yes is remembered');

	asked.length = 0;
	at += VERIFIED_FOR_MS;
	const third = verifier('realm', ['q1'], {}, { ...options, memory: memory() });
	assert.deepEqual(await third.first(), ['realm']);
	await third.rest();
	assert.deepEqual(asked, ['q1']);
});

test('the memory of one realm says nothing about another, and broken storage is no memory', () => {
	const saved = storage();
	verifiedMemory('realm-a', { storage: saved }).add('q1');
	assert.deepEqual(verifiedMemory('realm-a', { storage: saved }).ids(), ['q1']);
	assert.deepEqual(verifiedMemory('realm-b', { storage: saved }).ids(), []);
	const refuses = { getItem: () => { throw new Error('denied'); }, setItem: () => { throw new Error('denied'); } };
	const memory = verifiedMemory('realm-a', { storage: refuses });
	memory.add('q1');
	assert.deepEqual(memory.ids(), []);
	// A time in the future (a clock set back) is not trusted either.
	verifiedMemory('realm-c', { storage: saved, now: () => 5000 }).add('q1');
	assert.deepEqual(verifiedMemory('realm-c', { storage: saved, now: () => 1000 }).ids(), []);
});
