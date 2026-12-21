import assert from 'node:assert/strict';
import test from 'node:test';
import { isDemoEnvironment, isStagingEnvironment, showsDemoDataBanner } from './demo-environment.js';

test('only the demo portal shows the demo-data banner; staging shows its own notice', () => {
  assert.equal(showsDemoDataBanner('demo'), true);
  assert.equal(showsDemoDataBanner(' Demo '), true);
  assert.equal(showsDemoDataBanner('staging'), false);
  assert.equal(isStagingEnvironment('staging'), true);
  assert.equal(isStagingEnvironment('demo'), false);
  for (const env of ['ic', 'production', 'local', 'test', '', null, undefined]) {
    assert.equal(showsDemoDataBanner(env), false, String(env));
    assert.equal(isStagingEnvironment(env), false, String(env));
  }
});

test('demo and staging keep the demo privacy and terms; production does not', () => {
  assert.equal(isDemoEnvironment('demo'), true);
  assert.equal(isDemoEnvironment('staging'), true);
  assert.equal(isDemoEnvironment('ic'), false);
  assert.equal(isDemoEnvironment(undefined), false);
});
