import assert from 'node:assert/strict';
import test from 'node:test';
import { deferred, mountPage, waitFor } from '../../routes/my-dashboard/dashboard-harness.js';

const TEXT = [
  { kind: 'title', text: 'Before you sign in' },
  { kind: 'text', runs: [{ text: 'This is a test.' }] },
  { kind: 'box', runs: [{ text: 'I accept the ' }, { text: 'Terms of Use', href: 'https://example.org/terms' }] },
  { kind: 'button', text: 'Go on' },
];
/** A registry whose text has the checksum `sha256`, '' when it has no text. */
const set = (sha256) => async () => JSON.stringify({ success: true, blocks: sha256 ? TEXT : [], changes: sha256 ? [{ set_at: 1, sha256 }] : [] });
const CANCELLED = 'cancelled';

/** The portal with its sign-in screen, which has asked `call` for the text; `signIn` presses "Sign in". */
async function portal(t, call, { read = true } = {}) {
  let answer = call;
  const { window, load } = await mountPage(t, '/', { component: '/src/lib/components/SignInScreen.svelte' });
  const screen = await load('/src/lib/legal/signin-screen.js');
  const asked = screen.readSignInText(() => answer());
  if (read) await asked;
  const signedIn = [];
  const button = (kind) => window.document.querySelector(`.${kind}`);
  return {
    window, button, signedIn,
    become: (next) => { answer = next; return screen.readSignInText(); },
    answers: (next) => { answer = next; },
    signIn: () => screen.throughSignInScreen(async () => { signedIn.push('in'); return 'in'; }, CANCELLED),
    dialog: () => window.document.querySelector('[role=dialog]'),
    tick: () => new Promise((r) => setTimeout(r)),
  };
}

test('with no text set, "Sign in" goes straight to Internet Identity', async (t) => {
  const { signIn, signedIn, dialog } = await portal(t, set(''));
  const result = signIn();
  assert.deepEqual(signedIn, ['in'], 'in the tick of the click');
  assert.equal(await result, 'in');
  assert.equal(dialog(), null);
});

test('the text is accepted before Internet Identity, once, and again when it changes', async (t) => {
  const { signIn, signedIn, dialog, button, become, tick } = await portal(t, set('first'));
  const result = signIn();
  await tick();
  assert.equal(dialog().querySelector('h1').textContent, 'Before you sign in');
  assert.equal(dialog().querySelector('a').getAttribute('href'), 'https://example.org/terms');
  assert.equal(button('go').textContent.trim(), 'Go on');
  assert.equal(button('go').disabled, true, 'the box is not ticked');
  dialog().querySelector('input').click();
  await tick();
  assert.deepEqual([button('go').disabled, signedIn], [false, []]);
  button('go').click();
  assert.deepEqual(signedIn, ['in'], 'in the tick of the click');
  assert.equal(await result, 'in');
  await tick();
  assert.equal(dialog(), null);

  signIn();
  assert.equal(signedIn.length, 2, 'accepted already');

  await become(set('second'));
  signIn();
  await tick();
  assert.equal(signedIn.length, 2);
  assert.equal(dialog().querySelector('input').checked, false);
  button('cancel').click();

  await become(set('first'));
  signIn();
  assert.equal(signedIn.length, 3, 'the text accepted before is in use again');
});

test('Cancel and Escape sign nobody in', async (t) => {
  const { window, signIn, signedIn, dialog, button, tick } = await portal(t, set('first'));
  for (const leave of [
    () => button('cancel').click(),
    () => window.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape' })),
  ]) {
    const result = signIn();
    await tick();
    leave();
    assert.equal(await result, CANCELLED);
    await tick();
    assert.equal(dialog(), null);
  }
  assert.deepEqual(signedIn, []);
});

test('a text that is still on its way is waited for, and one that does not come can be asked for again', async (t) => {
  const slow = deferred();
  const { signIn, signedIn, dialog, button, answers, tick } = await portal(t, () => slow.promise, { read: false });
  signIn();
  await tick();
  assert.match(dialog().textContent, /signin_screen\.loading/);
  assert.equal(button('go').disabled, true);
  slow.resolve(null);
  await waitFor(() => dialog().querySelector('[role=alert]'));
  assert.match(dialog().textContent, /signin_screen\.failed/);
  answers(set('first'));
  button('go').click();
  await waitFor(() => dialog().querySelector('input'));
  assert.match(dialog().textContent, /This is a test\./);
  assert.deepEqual(signedIn, []);
});

test('when the registry turns out to have no text, the screen needs no box', async (t) => {
  const slow = deferred();
  const { signIn, signedIn, button, tick } = await portal(t, () => slow.promise, { read: false });
  const result = signIn();
  await tick();
  slow.resolve(await set('')());
  await waitFor(() => !button('go').disabled);
  button('go').click();
  assert.equal(await result, 'in');
  assert.deepEqual(signedIn, ['in']);
});

test('after a failure, the next "Sign in" asks the registry again', async (t) => {
  const { signIn, dialog, answers } = await portal(t, async () => { throw new Error('offline'); });
  answers(set('first'));
  signIn();
  await waitFor(() => dialog()?.querySelector('input'));
  assert.match(dialog().textContent, /This is a test\./);
});

test('a browser that keeps nothing asks each time', async (t) => {
  const { window, signIn, signedIn, dialog, button, tick } = await portal(t, set('first'));
  t.mock.method(Object.getPrototypeOf(window.localStorage), 'getItem', () => { throw new Error('no storage'); });
  t.mock.method(Object.getPrototypeOf(window.localStorage), 'setItem', () => { throw new Error('no storage'); });
  for (const times of [1, 2]) {
    signIn();
    await tick();
    dialog().querySelector('input').click();
    await tick();
    button('go').click();
    await tick();
    assert.equal(signedIn.length, times);
  }
});
