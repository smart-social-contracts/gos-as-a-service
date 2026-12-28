import assert from 'node:assert/strict';
import test from 'node:test';
import { REALM_FILTERS, filterRealmRows, realmStatus } from './realm-rows.js';

const live = (raw_status) => ({ cardKind: 'live', raw_status });

test('a realm has one status, from its deployment, its registry row or its teardown', () => {
  const group = (card, entry = null) => realmStatus(card, entry).group;
  assert.equal(group(live('completed'), { listing_status: 'live' }), 'live');
  assert.equal(group(live('completed'), { listing_status: 'setup' }), 'setup');
  assert.equal(realmStatus(live('completed'), null).label, 'dashboard.registering_realm');
  assert.equal(realmStatus(live('extensions'), null).label, 'dashboard.status_deploying');
  for (const status of ['failed', 'failed_verification', 'cancelled']) assert.equal(group(live(status)), 'failed', status);
  assert.equal(realmStatus(live('completed'), null, false).label, 'dashboard.status_checking');
  const troubled = (raw_status, progress) => realmStatus({ ...live(raw_status), progress }, { listing_status: 'live' });
  assert.deepEqual(troubled('completed', { isFailed: true }), { group: 'failed', label: 'dashboard.status_errors' });
  assert.deepEqual(troubled('extensions', { isBlocked: true }), { group: 'failed', label: 'dashboard.status_blocked' });
  assert.deepEqual(troubled('extensions', { isStalled: true }), { group: 'failed', label: 'dashboard.status_stalled' });
  assert.equal(group({ cardKind: 'destroying', raw_status: 'completed' }), 'progress');
  assert.equal(group({ cardKind: 'destroy_failed', raw_status: 'completed' }), 'failed');
  assert.equal(group({ cardKind: 'destroyed', raw_status: 'destroyed' }), 'destroyed');
});

test('the list is narrowed by filter and by name or backend id', () => {
  const rows = [
    { card: { realm_name: 'Agora', backend_canister_id: 'mkkas-iiaaa' }, status: { group: 'live' } },
    { card: { realm_name: 'Test realm', backend_canister_id: '' }, status: { group: 'failed' } },
  ];
  const names = (...args) => filterRealmRows(rows, ...args).map(({ card }) => card.realm_name);
  assert.deepEqual(names('', 'all'), ['Agora', 'Test realm']);
  assert.deepEqual(names(' AGO ', 'all'), ['Agora']);
  assert.deepEqual(names('mkkas', 'all'), ['Agora']);
  assert.deepEqual(names('', 'failed'), ['Test realm']);
  assert.deepEqual(names('agora', 'failed'), []);
});

test('every filter and status has its English text', async () => {
  const { readFileSync } = await import('node:fs');
  const { dashboard } = JSON.parse(readFileSync(new URL('./i18n/locales/en.json', import.meta.url), 'utf8'));
  for (const key of ['all', ...REALM_FILTERS]) assert.ok(dashboard[`filter_${key}`], key);
  const source = readFileSync(new URL('./realm-rows.js', import.meta.url), 'utf8');
  const labels = [...source.matchAll(/status\('\w+', '(\w+)'\)/g)].map(([, label]) => label);
  assert.equal(labels.length, 12);
  for (const key of labels) assert.ok(dashboard[key], key);
});
