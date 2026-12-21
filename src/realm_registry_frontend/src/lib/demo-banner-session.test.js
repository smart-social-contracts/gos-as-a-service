import assert from 'node:assert/strict';
import test from 'node:test';
import { HIDDEN_KEY, hideForSession, readHiddenForSession } from './demo-banner-session.js';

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

test('the demo banner shows until it is hidden, and stays hidden for the rest of the session', () => {
  const storage = memoryStorage();
  assert.equal(readHiddenForSession(() => storage), false, 'shown on a fresh visit');
  hideForSession(() => storage);
  assert.equal(storage.getItem(HIDDEN_KEY), '1');
  assert.equal(readHiddenForSession(() => storage), true, 'still hidden after a reload in the same tab');
  assert.equal(readHiddenForSession(() => memoryStorage()), false, 'back in a new session');
});

test('where site data is blocked, the banner stays and hiding it does not throw', () => {
  assert.equal(readHiddenForSession(blocked), false);
  assert.doesNotThrow(() => hideForSession(blocked));
});

test('the staging notice is hidden under its own key, not the demo banner\'s', () => {
  const storage = memoryStorage();
  hideForSession(() => storage, 'staging_notice_hidden');
  assert.equal(readHiddenForSession(() => storage, 'staging_notice_hidden'), true, 'still hidden after a reload');
  assert.equal(readHiddenForSession(() => storage), false, 'the demo key is untouched');
  assert.equal(storage.getItem(HIDDEN_KEY), null);
});
