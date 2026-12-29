import assert from 'node:assert/strict';
import test from 'node:test';
import { deferred, mountPage, waitFor } from '../../routes/my-dashboard/dashboard-harness.js';

const text = (words) => [
  { kind: 'title', text: 'Terms of Use' },
  { kind: 'heading', text: '1. Who' },
  { kind: 'text', runs: [{ text: words }, { text: ' Write to ', bold: true }, { text: 'us', href: 'mailto:us@example.org' }] },
];
const SET = [text('We are <b>us</b>.'), text('We moved.')];
const DATES = [Date.UTC(2026, 11, 28) / 1000, Date.UTC(2027, 0, 5) / 1000];

const answer = (args, texts = SET) => {
  const { version = texts.length } = JSON.parse(args);
  return JSON.stringify({ success: true, version, blocks: texts[version - 1] ?? [], versions: DATES.slice(0, texts.length) });
};

async function open(t, address, call) {
  const { window, visit } = await mountPage(t, address, { call });
  const article = () => window.document.querySelector('article');
  const read = async () => {
    await new Promise((r) => setTimeout(r)); // the page draws after the visit
    await waitFor(() => article().getAttribute('aria-busy') === 'false');
    return article().textContent.replace(/\s+/g, ' ');
  };
  return { article, read, visit };
}

test('the legal page: an earlier version says so, and a link to the current text replaces it', async (t) => {
  const { article, read, visit } = await open(t, '/terms?version=1', async (method, [args]) => answer(args));
  const first = await read();
  assert.match(first, /This is an earlier version, replaced on 2027-01-05\./);
  assert.ok(first.includes('We are <b>us</b>.') && !article().querySelector('b'), 'markup is shown as text');
  assert.equal(article().querySelector('h1').textContent, 'Terms of Use');
  assert.equal(article().querySelector('h2').textContent, '1. Who');
  const links = [...article().querySelectorAll('a')].map((a) => a.getAttribute('href'));
  assert.deepEqual(links, ['/terms', 'mailto:us@example.org', '?version=1', '?version=2']);

  visit('/terms');
  const current = await read();
  assert.ok(current.includes('We moved.') && !current.includes('earlier version'), current);
});

test('the legal page: an answer that comes after the visitor went on is not shown', async (t) => {
  const slow = deferred();
  const { read, visit } = await open(t, '/privacy?version=1', async (method, [args]) => {
    if (JSON.parse(args).version) await slow.promise;
    return answer(args);
  });
  visit('/privacy');
  assert.match(await read(), /We moved\./);
  slow.resolve();
  await new Promise((r) => setTimeout(r, 50));
  assert.match(await read(), /We moved\./);
});

test('the legal page: what it says when a version is missing, no text is set, the registry is older, or it is down', async (t) => {
  const noVersion = async (method, [args]) =>
    JSON.parse(args).version ? '{"success": false, "error": "terms has no version 9"}' : answer(args);
  const throws = (message) => async () => { throw new Error(message); };
  for (const [name, address, call, says] of [
    ['missing', '/terms?version=9', noVersion, 'The version you asked for could not be shown. This is the current text.'],
    ['none', '/terms', async (method, [args]) => answer(args, []), 'This text has not been published here yet.'],
    ['older', '/privacy', throws("Canister abc has no query method 'get_legal_text'."), 'This text has not been published here yet.'],
    ['down', '/terms', throws('offline'), 'This text could not be loaded. Please reload the page.'],
  ]) {
    await t.test(name, async (t) => {
      const shown = await (await open(t, address, call)).read();
      assert.ok(shown.includes(says), shown);
    });
  }
});
