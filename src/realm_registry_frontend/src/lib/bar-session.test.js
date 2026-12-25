import assert from 'node:assert/strict';
import test from 'node:test';
import { hiddenKey, hideForSession, readHiddenForSession } from './bar-session.js';

function memoryStorage() {
  const items = new Map();
  return {
    getItem: (key) => (items.has(key) ? items.get(key) : null),
    setItem: (key, value) => items.set(key, String(value)),
  };
}

const blocked = () => {
  throw new DOMException('The operation is insecure.', 'SecurityError');
};

test('a bar shows until it is hidden, and stays hidden for the rest of the session; the other bar stays', () => {
  const storage = memoryStorage();
  assert.equal(readHiddenForSession(() => storage, 'alpha'), false, 'shown on a fresh visit');
  hideForSession(() => storage, 'alpha');
  assert.equal(storage.getItem(hiddenKey('alpha')), '1');
  assert.equal(readHiddenForSession(() => storage, 'alpha'), true, 'still hidden after a reload in the same tab');
  assert.equal(readHiddenForSession(() => storage, 'staging'), false, 'the other bar has its own Hide');
  assert.equal(readHiddenForSession(() => memoryStorage(), 'alpha'), false, 'back in a new session');
});

test('where site data is blocked, the banner stays and hiding it does not throw', () => {
  assert.equal(readHiddenForSession(blocked, 'alpha'), false);
  assert.doesNotThrow(() => hideForSession(blocked, 'alpha'));
});
