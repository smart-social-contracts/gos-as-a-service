import assert from 'node:assert/strict';
import test from 'node:test';
import { fetchUserBillingSummary, fetchUserCreditBalance, readCreditsRecord, readTransactions } from './user-credits.js';

const PRINCIPAL = 'kpbof-gom7k-b4gsj-sfmka-fvbac-y72nv-sb7f2-b4v4e-4557j-erlzq-2qe';

function quietly(fn) {
	const original = console.warn;
	console.warn = () => {};
	return fn().finally(() => {
		console.warn = original;
	});
}

test('a balance the registry answers is read as it is', async () => {
	const registry = { get_credits: async () => ({ Ok: { balance: 12n, total_purchased: 20n, total_spent: 8n } }) };
	assert.deepEqual(await readCreditsRecord(registry, PRINCIPAL), { balance: 12, total_purchased: 20, total_spent: 8 });
});

test('a refused or failed balance read is null, never 0', async () => {
	await quietly(async () => {
		const refused = { get_credits: async () => ({ Err: 'Only the principal itself, the billing service or a controller may read an account' }) };
		assert.equal(await readCreditsRecord(refused, PRINCIPAL), null);
		const down = { get_credits: async () => { throw new Error('IC0508'); } };
		assert.equal(await readCreditsRecord(down, PRINCIPAL), null);
	});
});

test('transactions the registry answers are read; a refusal is null, never an empty list', async () => {
	const ok = { get_transactions: async () => ({ Ok: [{ amount: 5n, transaction_type: 'hold', timestamp: 1.0 }] }) };
	assert.deepEqual(await readTransactions(ok, PRINCIPAL), [{ amount: 5, transaction_type: 'hold', timestamp: 1 }]);
	await quietly(async () => {
		assert.equal(await readTransactions({ get_transactions: async () => ({ Err: 'refused' }) }, PRINCIPAL), null);
	});
});

test('signed out: nothing is read', async () => {
	assert.equal(await fetchUserCreditBalance(null), null);
	assert.equal(await fetchUserBillingSummary(null), null);
});
