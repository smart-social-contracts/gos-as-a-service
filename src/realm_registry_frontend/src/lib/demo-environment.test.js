import assert from 'node:assert/strict';
import test from 'node:test';
import { isDemoEnvironment } from './demo-environment.js';

test('demo and staging keep the demo privacy and terms; production does not', () => {
  assert.equal(isDemoEnvironment('demo'), true);
  assert.equal(isDemoEnvironment('staging'), true);
  assert.equal(isDemoEnvironment('ic'), false);
  assert.equal(isDemoEnvironment(undefined), false);
});
