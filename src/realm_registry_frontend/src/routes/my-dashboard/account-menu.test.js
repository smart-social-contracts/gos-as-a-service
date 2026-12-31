/** The account's menu on the member's own pages (dashboard-harness.js): the way to sign out, and the account ID. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { PRINCIPAL, mountPage, waitFor } from './dashboard-harness.js';

const registry = {
  my_voucher_redemptions: () => '[]',
  get_invitation_mode: () => ({ Ok: 'enabled' }),
  is_principal_activated: () => ({ Err: 'not_activated' }),
};
const call = async (method) => registry[method]?.() ?? null;

test('My Dashboard signs out from the account menu and goes back to the globe', async (t) => {
  const { window, visited } = await mountPage(t, '/my-dashboard', { call });
  const { document } = window;
  const find = (selector) => document.querySelector(selector);
  await waitFor(() => find('.tab') && find('.principal-text'));
  const menu = find('.auth-menu');
  const press = (key) => find('.auth-btn').dispatchEvent(new window.KeyboardEvent('keydown', { key, bubbles: true }));
  assert.equal(menu.hidden, true);
  find('.auth-btn').click();
  await waitFor(() => !menu.hidden);
  assert.equal(menu.hidden, false);
  assert.equal(find('.principal-text').textContent, PRINCIPAL);

  press('a');
  find('h1').click();
  await waitFor(() => menu.hidden);
  assert.equal(menu.hidden, true, 'a click elsewhere closes it');
  find('.auth-btn').click();
  await waitFor(() => !menu.hidden);
  press('Escape');
  await waitFor(() => menu.hidden);
  assert.equal(menu.hidden, true, 'Escape closes it');
  assert.equal(document.activeElement, find('.auth-btn'));

  find('.auth-btn').click();
  await waitFor(() => !menu.hidden);
  find('.menu-option-danger').focus();
  find('.create-realm-btn').focus();
  await waitFor(() => menu.hidden);
  assert.equal(menu.hidden, true, 'it closes when the focus leaves');

  find('.auth-btn').click();
  find('.menu-option-danger').click();
  await waitFor(() => visited.length === 2);
  assert.deepEqual(visited, ['logout', '/']);
});

test('without an invitation, the notice asks for one and opens the box for the code', async (t) => {
  const { window } = await mountPage(t, '/my-dashboard', { call });
  const find = (selector) => window.document.querySelector(selector);
  await waitFor(() => find('.invitation-notice'));
  assert.equal(window.document.querySelectorAll('.request-invitation').length, 1);
  find('.notice-actions button').click();
  await waitFor(() => find('.voucher-input'));
  assert.match(find('.tab.active').textContent, /dashboard\.billing_tab/);
  assert.equal(find('.notice-actions button'), null, 'the box is on this tab');
});

test('every language has the texts of the invitation notice', () => {
  const locales = new URL('../../lib/i18n/locales/', import.meta.url);
  for (const file of readdirSync(locales)) {
    const { dashboard, alpha_access } = JSON.parse(readFileSync(new URL(file, locales), 'utf8'));
    assert.ok(dashboard.invitation_needed && dashboard.have_code && alpha_access.body, file);
  }
});
