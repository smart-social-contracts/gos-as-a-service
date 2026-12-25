/**
 * A deployment whose Retry was clicked is "retrying" until the registry has taken the credits again: its card shows it
 * in progress, with no Retry or Delete button, which the installer would refuse meanwhile (dashboard-harness.js mounts
 * the real page).
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { PRINCIPAL, mountDashboard, waitFor } from './dashboard-harness.js';

const RETRYING = {
  job_id: 'job-retry',
  realm_name: 'Second Try',
  status: 'retrying',
  caller_principal: PRINCIPAL,
  backend_canister_id: '',
  frontend_canister_id: '',
  // In seconds, as the installer reports them; the failed attempt's end is left in completed_at.
  created_at: Math.floor(Date.now() / 1000) - 300,
  completed_at: Math.floor(Date.now() / 1000) - 60,
  error: 'the subnet ran out of capacity',
};
// A retrying job is no stalled one, although it carries the end of the attempt that failed.

test('a deployment being retried shows in progress, with no Retry or Delete button', async (t) => {
  const window = await mountDashboard(t, {
    jobs: [RETRYING],
    async call(method) {
      throw new Error(`${method} is not mocked`);
    },
  });
  const card = () => window.document.querySelector('.progress-description')?.textContent ?? '';
  await waitFor(() => card() !== '');
  assert.equal(card(), 'Retrying: the registry is taking the credits for this deployment again.');
  const buttons = [...window.document.querySelectorAll('button')].map((b) => b.textContent.trim());
  assert.ok(!buttons.some((label) => /retry/i.test(label)), `no Retry button: ${buttons}`);
  assert.equal(window.document.querySelector('.delete-deployment-btn'), null);
  assert.equal(window.document.querySelector('a.track-btn')?.textContent.trim(), 'Track deployment →');
});
