import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { alphaNoticeDismissal, alphaNoticeText, readAlphaNotice } from './alpha-notice.js';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');

test("the portal's own words show until a controller sets others, and with a registry that has no such setting", () => {
  for (const value of [{}, undefined, null, 'text', ['en']]) {
    assert.equal(alphaNoticeText(readAlphaNotice(value), 'title', 'es', 'own'), 'own', String(value));
  }
});

test("the controller's words come in the visitor's language, else in English, else the portal's own", () => {
  const notice = readAlphaNotice({ en: { title: 'New', body: 'Text' }, es: { title: 'Nuevo' } });
  assert.equal(alphaNoticeText(notice, 'title', 'es', 'own'), 'Nuevo');
  assert.equal(alphaNoticeText(notice, 'body', 'es', 'own'), 'Text');
  assert.equal(alphaNoticeText(notice, 'title', 'zh-CN', 'own'), 'New');
  assert.equal(alphaNoticeText(notice, 'title', null, 'own'), 'New');
  assert.equal(alphaNoticeText(notice, 'what', 'en', 'own'), 'own');
});

test('only false takes the box away', () => {
  assert.equal(readAlphaNotice(false), false);
  assert.notEqual(readAlphaNotice(undefined), false, 'a failed or older registry never hides it');
});

test('closing the box lasts until the words change', () => {
  assert.equal(alphaNoticeDismissal({}), 'true', 'who closed it before this setting existed is not asked again');
  assert.notEqual(alphaNoticeDismissal({ en: { title: 'New' } }), alphaNoticeDismissal({}));
  assert.notEqual(alphaNoticeDismissal({ en: { title: 'New' } }), alphaNoticeDismissal({ en: { title: 'Newer' } }));
});

test('the box shows its words as text, never as HTML', () => {
  assert.doesNotMatch(read('./components/AlphaAccessNotice.svelte'), /@html/);
});

test('the home page shows it in every environment, whatever the invitation mode, to visitors not signed in', () => {
  const page = read('../routes/+page.svelte');
  assert.match(
    page,
    /\{#if alphaNotice && !authLoading && !isLoggedIn && !alphaNoticeDismissed\}\s*<div class="alpha-notice-slot">\s*<AlphaAccessNotice \/>/
  );
  assert.match(page, /on:click=\{dismissAlphaNotice\}/);
  assert.doesNotMatch(page, /invitation_?mode|gos_environment/i);
});
