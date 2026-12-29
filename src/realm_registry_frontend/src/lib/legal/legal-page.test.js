import assert from 'node:assert/strict';
import test from 'node:test';
import { mountPage, waitFor } from '../../routes/my-dashboard/dashboard-harness.js';

const BLOCKS = [
  { kind: 'title', text: 'Terms of Use' },
  { kind: 'heading', text: '1. Who' },
  { kind: 'text', runs: [{ text: 'We are <b>us</b>.' }, { text: ' Write to ', bold: true }, { text: 'us', href: 'mailto:us@example.org' }] },
];
const CHANGES = [Date.UTC(2026, 11, 28) / 1000, Date.UTC(2027, 0, 5) / 1000].map((set_at) => ({ set_at, sha256: 'aa' }));
const answer = (blocks = BLOCKS, changes = CHANGES) => async () => JSON.stringify({ success: true, blocks, changes });

async function open(t, address, call) {
  const { window } = await mountPage(t, address, { call });
  const article = () => window.document.querySelector('article');
  const read = async () => {
    await new Promise((r) => setTimeout(r)); // the page draws after the visit
    await waitFor(() => article().getAttribute('aria-busy') === 'false');
    return article().textContent.replace(/\s+/g, ' ');
  };
  return { article, read };
}

test('the legal page: the text in use, as text and never as markup, with the day it last changed', async (t) => {
  const { article, read } = await open(t, '/terms', answer());
  const shown = await read();
  assert.ok(shown.includes('We are <b>us</b>.') && !article().querySelector('b'), shown);
  assert.match(shown, /Last changed on 2027-01-05\./);
  assert.equal(article().querySelector('h1').textContent, 'Terms of Use');
  assert.equal(article().querySelector('h2').textContent, '1. Who');
  assert.deepEqual([...article().querySelectorAll('a')].map((a) => a.getAttribute('href')), ['mailto:us@example.org']);
});

test('the legal page: what it says when no text is set, the registry is older, or it is down', async (t) => {
  const throws = (message) => async () => { throw new Error(message); };
  for (const [name, address, call, says] of [
    ['none', '/terms', answer([], []), 'This text has not been published here yet.'],
    ['older', '/privacy', throws("Canister abc has no query method 'get_legal_text'."), 'This text has not been published here yet.'],
    ['down', '/terms', throws('offline'), 'This text could not be loaded. Please reload the page.'],
  ]) {
    await t.test(name, async (t) => {
      const shown = await (await open(t, address, call)).read();
      assert.ok(shown.includes(says), shown);
    });
  }
});
