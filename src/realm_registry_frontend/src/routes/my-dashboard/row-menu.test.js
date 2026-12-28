/**
 * The "⋯" menu of a realm's row. It has its own file, so its own process: Svelte keeps the `document` of the first page
 * mounted in a process, where the page looks for its open menus.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { PRINCIPAL, mountDashboard, waitFor } from './dashboard-harness.js';

test('a row menu closes on a click elsewhere, on Escape with the focus back on its button, and when the focus leaves', async (t) => {
  const failed = { job_id: 'job-1', realm_name: 'River', status: 'failed', caller_principal: PRINCIPAL, created_at: 1 };
  const { document } = await mountDashboard(t, { jobs: [failed], call: async () => null });
  await waitFor(() => document.querySelector('.row-menu'));
  const { KeyboardEvent } = document.defaultView;
  const menu = document.querySelector('.row-menu');
  const [summary, item] = [menu.querySelector('summary'), menu.querySelector('button')];
  menu.open = true;
  summary.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true }));
  assert.equal(menu.open, true);
  document.querySelector('h1').click();
  assert.equal(menu.open, false);
  menu.open = true;
  item.focus();
  assert.equal(menu.open, true);
  item.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  assert.equal(menu.open, false);
  assert.equal(document.activeElement, summary);
  menu.open = true;
  document.querySelector('.copy-btn').focus();
  assert.equal(menu.open, false);
});
