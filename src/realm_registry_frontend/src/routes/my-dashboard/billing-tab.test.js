/** The Billing tab of the real My Dashboard page, on a build that names no card payment service (as staging's). */
import test from 'node:test';
import assert from 'node:assert/strict';
import { mountDashboard, waitFor } from './dashboard-harness.js';

const registry = {
  my_voucher_redemptions: () => '[]',
  get_invitation_mode: () => ({ Ok: 'disabled' }),
  redeem_voucher: () => JSON.stringify({ success: true, message: 'Added 50 credits', balance: 50 }),
};

async function openBilling(t) {
  const calls = [];
  const { document } = await mountDashboard(t, {
    jobs: [],
    async call(method, args) {
      calls.push([method, ...args]);
      if (!registry[method]) throw new Error(`${method} is not mocked`);
      return registry[method]();
    },
  });
  const tab = () => [...document.querySelectorAll('.tab')].find((b) => b.textContent.includes('dashboard.billing_tab'));
  await waitFor(tab);
  assert.ok(tab(), 'the Billing tab is there');
  tab().click();
  await waitFor(() => document.querySelector('.voucher-section') && document.querySelector('.balance-value'));
  return { document, calls };
}

test('without a card payment service the Billing tab still shows the balance, and only the buy button is off', async (t) => {
  const { document } = await openBilling(t);
  assert.equal(document.querySelector('.balance-value').textContent, '0');
  const buy = document.querySelector('.topup-btn');
  assert.equal(buy.disabled, true);
  assert.equal(buy.textContent.trim(), 'Buy credits');
  assert.equal(document.querySelector('.topup-unavailable').textContent, 'Not available');
});

test('without a card payment service a voucher can be redeemed', async (t) => {
  const { document, calls } = await openBilling(t);
  const input = document.querySelector('.voucher-input');
  input.value = 'CODE-1';
  input.dispatchEvent(new document.defaultView.Event('input'));
  await waitFor(() => !document.querySelector('.voucher-btn').disabled);
  document.querySelector('.voucher-btn').click();
  await waitFor(() => document.querySelector('.success-message'));
  assert.equal(document.querySelector('.success-message').textContent, 'Added 50 credits');
  assert.deepEqual(calls.find(([method]) => method === 'redeem_voucher'), ['redeem_voucher', 'CODE-1']);
});
