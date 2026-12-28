import assert from 'node:assert/strict';
import test from 'node:test';
import { deferred, mountPage, waitFor } from '../../routes/my-dashboard/dashboard-harness.js';

const SET = ['# Terms of Use\n## 1. Who\nWe are <b>us</b>.', '# Terms of Use\n## 1. Who\nWe moved.'];
const DATES = [Date.UTC(2026, 11, 28) / 1000, Date.UTC(2027, 0, 5) / 1000];

const answer = (args, texts = SET) => {
  const { version = texts.length } = JSON.parse(args);
  return JSON.stringify({ success: true, version, text: texts[version - 1] ?? '', versions: DATES.slice(0, texts.length) });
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
  assert.deepEqual([...article().querySelectorAll('a')].map((a) => a.getAttribute('href')), ['/terms', '?version=1', '?version=2']);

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

test('the legal page: what it says when a version is missing, the registry is older, or it is down', async (t) => {
  await t.test('missing', async (t) => {
    const { read } = await open(t, '/terms?version=9', async (method, [args]) =>
      JSON.parse(args).version ? '{"success": false, "error": "terms has no version 9"}' : answer(args));
    assert.match(await read(), /The version you asked for could not be shown\. This is the current text\./);
  });
  for (const [name, message, alert] of [
    ['older', "Canister abc has no query method 'get_legal_text'.", false],
    ['down', 'offline', true],
  ]) {
    await t.test(name, async (t) => {
      const { read } = await open(t, '/terms', async () => { throw new Error(message); });
      const text = await read();
      assert.equal(text.includes('could not be loaded'), alert, text);
      assert.ok(text.includes('Access is by invitation'), "the portal's own text");
    });
  }
});
