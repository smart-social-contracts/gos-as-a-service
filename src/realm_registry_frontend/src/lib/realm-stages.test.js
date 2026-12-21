import assert from 'node:assert/strict';
import test from 'node:test';
import { computeKpis } from './globe/hex-data.js';
import { kpiStageParts } from './realm-stages.js';

const REALMS = [
  { id: 'a', realm_stage: 'alpha', users_count: 10 },
  { id: 'b', realm_stage: 'alpha', users_count: 5 },
  { id: 'c', realm_stage: 'production', users_count: 100 },
];

test('unlisted realms count in the realm total and nowhere else', () => {
  const kpis = computeKpis(REALMS, {}, 4);
  assert.equal(kpis.totalRealms, 7);
  assert.equal(kpis.totalUsers, 115);
  assert.equal(kpis.unlisted, 4);
  assert.deepEqual(kpis.stageCounts, { alpha: 2, production: 1 });
});

test('without a count the totals are the listed realms', () => {
  const kpis = computeKpis(REALMS, {});
  assert.equal(kpis.totalRealms, 3);
  assert.equal(kpis.unlisted, 0);
});

test('the counts line starts with Unlisted, in gray, then the stages in order', () => {
  const parts = kpiStageParts(computeKpis(REALMS, {}, 4));
  assert.deepEqual(parts.map((p) => [p.id, p.count, p.labelKey]), [
    ['unlisted', 4, 'globe.unlisted'],
    ['alpha', 2, 'stages.alpha.label'],
    ['production', 1, 'stages.production.label'],
  ]);
  assert.equal(parts[0].marker, '#9CA3AF');
  assert.equal(parts[0].label, 'Unlisted');
});

test('no unlisted realms, no Unlisted part', () => {
  assert.deepEqual(kpiStageParts(computeKpis(REALMS, {}, 0)).map((p) => p.id), ['alpha', 'production']);
});
