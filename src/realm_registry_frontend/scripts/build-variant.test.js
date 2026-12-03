import assert from 'node:assert/strict';
import test from 'node:test';
import { resolveBuildVariant } from './build-variant.js';

test('resolveBuildVariant: unset or empty is production', () => {
  assert.equal(resolveBuildVariant({}), 'production');
  assert.equal(resolveBuildVariant({ GAAS_BUILD_VARIANT: '' }), 'production');
  assert.equal(resolveBuildVariant({ GAAS_BUILD_VARIANT: 'production' }), 'production');
});

test('resolveBuildVariant: only the exact value test opts in', () => {
  assert.equal(resolveBuildVariant({ GAAS_BUILD_VARIANT: 'test' }), 'test');
});

test('resolveBuildVariant: anything else fails the build', () => {
  for (const raw of ['Test', 'TEST', ' test', 'true', '1', 'staging', 'demo']) {
    assert.throws(() => resolveBuildVariant({ GAAS_BUILD_VARIANT: raw }), /GAAS_BUILD_VARIANT/);
  }
});
