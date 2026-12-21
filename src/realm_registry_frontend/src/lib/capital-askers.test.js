import assert from 'node:assert/strict';
import test from 'node:test';
import { createCapitalAskers } from './capital-askers.js';

function fakeWorkers() {
	const started = [];
	const start = () => {
		const worker = {
			asked: [],
			ended: false,
			postMessage: (m) => worker.asked.push(m),
			terminate: () => (worker.ended = true),
			answer: (capital) => worker.onmessage({ data: { id: worker.asked.shift().id, capital } })
		};
		started.push(worker);
		return worker;
	};
	return { started, start };
}

const here = async (id) => `here:${id}`;

test.beforeEach((t) => t.mock.method(console, 'warn', () => {}));

test('without web workers it asks on this thread', async () => {
	assert.equal(await createCapitalAskers(here, { start: null }).ask('q1'), 'here:q1');
});

test('the questions are spread over the workers, and each gets its own answer', async () => {
	const { started, start } = fakeWorkers();
	const askers = createCapitalAskers(here, { start, size: 2 });
	assert.equal(started.length, 0, 'no worker before the first question');
	const answers = Promise.all(['a', 'b', 'c'].map(askers.ask));
	assert.deepEqual(started.map((w) => w.asked.map((m) => m.canisterId)), [['a', 'c'], ['b']]);
	started[1].answer('cap-b');
	started[0].answer('cap-a');
	started[0].answer('cap-c');
	assert.deepEqual(await answers, ['cap-a', 'cap-b', 'cap-c']);
});

test('a worker that fails leaves its questions, and later ones, to this thread', async () => {
	const { started, start } = fakeWorkers();
	const askers = createCapitalAskers(here, { start, size: 2 });
	const answers = Promise.all(['a', 'b'].map(askers.ask));
	started[0].onerror({ message: 'blocked by CSP' });
	assert.deepEqual(await answers, ['here:a', 'here:b']);
	assert.ok(started.every((w) => w.ended));
	assert.equal(await askers.ask('c'), 'here:c');
	assert.equal(started.length, 2);
	const refused = createCapitalAskers(here, { start: () => { throw new Error('no workers'); }, size: 1 });
	assert.equal(await refused.ask('d'), 'here:d');
});

test('closing ends the workers and reads an open question as no capital; a later one starts new workers', async () => {
	const { started, start } = fakeWorkers();
	const askers = createCapitalAskers(here, { start, size: 1 });
	const open = askers.ask('a');
	askers.close();
	assert.equal(await open, '');
	assert.ok(started[0].ended);
	const next = askers.ask('b');
	started[1].answer('cap');
	assert.equal(await next, 'cap');
});
