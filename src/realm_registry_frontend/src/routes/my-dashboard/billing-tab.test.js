import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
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

for (const param of ['billing', 'credits']) {
  test(`without a card payment service ?tab=${param} opens the Billing tab`, async (t) => {
    t.mock.method(URLSearchParams.prototype, 'get', (name) => (name === 'tab' ? param : null));
    const { document } = await mountDashboard(t, { jobs: [], call: async (method) => registry[method]() });
    await waitFor(() => document.querySelector('.balance-value'));
    assert.match(document.querySelector('.tab.active').textContent, /dashboard\.billing_tab/);
    assert.ok(document.querySelector('.balance-value'));
  });
}

test('every language has the texts of the Billing tab', () => {
  const locales = new URL('../../lib/i18n/locales/', import.meta.url);
  for (const file of readdirSync(locales)) {
    const { dashboard } = JSON.parse(readFileSync(new URL(file, locales), 'utf8'));
    for (const key of ['billing_tab', 'current_balance', 'spent_this_month', 'predicted_this_month', 'topup_title']) {
      assert.ok(dashboard[key], `${file}: ${key}`);
    }
  }
});
