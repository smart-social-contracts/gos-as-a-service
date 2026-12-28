/** The "Connect an AI agent" tab: one link to paste, and a token only for an agent that cannot sign in through a browser. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mountDashboard, waitFor } from './dashboard-harness.js';

const TOKEN = 'rgmcp_test-token';
const REFUSED = () => Response.json({ error: 'no' }, { status: 429 });

/** Opens the tab; `refuse` names the token operations the server turns down, and `calls` keeps what was sent. */
async function openTab(t, { refuse = [], query = '?tab=connect' } = {}) {
  const calls = [];
  const tokens = [];
  t.mock.method(globalThis, 'fetch', async (url, { body }) => {
    const sent = JSON.parse(body);
    calls.push({ url: String(url), ...sent });
    if (refuse.includes(sent.nonce)) return REFUSED();
    if (sent.nonce === 'mint') {
      tokens.push({ id: 7, label: sent.label, scope: 'full', created_at: '2026-12-27T10:00:00Z', expires_at: 'soon' });
      return Response.json({ success: true, token: TOKEN });
    }
    if (sent.nonce === 'revoke') tokens[0].revoked = true;
    return Response.json({ tokens });
  });
  const window = await mountDashboard(t, { jobs: [], call: async () => ({ Err: 'none' }), identity: {}, query });
  const { document } = window;
  const find = (selector) => document.querySelector(selector);
  const has = (selector) => find(selector) !== null; // never hand an element to assert: printing one fills the memory
  const button = (key) => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === key);
  const type = (selector, value) => {
    find(selector).value = value;
    find(selector).dispatchEvent(new window.Event('input'));
  };
  await waitFor(() => has('.tokens-list .empty') || has('.tokens-list .error-message'));
  return { document, clipboard: window.navigator.clipboard, find, has, button, type, calls };
}

test('the link comes first and copies; tokens stay folded away, with no choice of access or system', async (t) => {
  const { document, clipboard, find, has, button } = await openTab(t);
  const link = find('.link-card code').textContent;
  assert.match(link, /^https:\/\/.+\/mcp$/);
  find('.link-card .copy-btn').click();
  await waitFor(() => button('connectClaude.copied'));
  assert.equal(await clipboard.readText(), link);
  assert.equal(find('details.advanced').open, false);
  assert.ok(has('details .generate-card') && has('details .tokens-list'));
  assert.equal(document.querySelectorAll('.connect-section select, .os-toggle').length, 0);
});

test('a new token comes from the server of the link, and takes the place of the form until the member is done', async (t) => {
  const { document, clipboard, find, has, button, type, calls } = await openTab(t);
  type('.generate-card input[type="text"]', ' My agent ');
  type('.generate-card input[type="number"]', '7');
  button('connectClaude.generate_btn').click();
  await waitFor(() => has('.token-item'));

  const api = find('.link-card code').textContent.replace(/\/mcp$/, '/api/mcp/tokens');
  const mint = calls.find((c) => c.nonce === 'mint');
  assert.deepEqual(mint, { url: api, nonce: 'mint', proof: new URL(api).origin, label: 'My agent', ttl_days: 7 });
  assert.equal(calls[0].url, `${api}/list`);
  assert.equal(find('.token-reveal code').textContent, TOKEN);
  assert.equal(has('.generate-card'), false);
  assert.equal(find('.panel').getAttribute('tabindex'), '-1');
  assert.ok(document.activeElement === find('.panel'), 'the focus is not on the new token');
  find('.token-reveal .primary-btn').focus();
  assert.doesNotMatch(find('.token-item').textContent, /full/);

  find('.token-reveal .copy-btn').click();
  await waitFor(() => button('connectClaude.copied'));
  assert.equal(await clipboard.readText(), TOKEN);

  button('connectClaude.done').click();
  await waitFor(() => has('.generate-card'));
  assert.equal(has('.token-reveal'), false);
  await waitFor(() => document.activeElement === find('.panel'));
  assert.ok(document.activeElement === find('.panel'), 'the focus is not on the form');
  assert.equal(find('.generate-card input[type="number"]').value, '30');

  button('connectClaude.revoke_btn').click();
  await waitFor(() => has('.revoked-pill'));
  assert.equal(calls.find((c) => c.nonce === 'revoke').url, `${api}/7/revoke`);
  assert.equal(button('connectClaude.revoke_btn') === undefined, true);
});

test('what the server refuses is said where the member asked for it', async (t) => {
  const { find, has, button } = await openTab(t, { refuse: ['revoke'] });
  button('connectClaude.generate_btn').click();
  await waitFor(() => has('.token-item'));
  button('connectClaude.revoke_btn').click();
  await waitFor(() => has('.tokens-list .error-message'));
  assert.equal(find('.tokens-list .error-message').textContent, 'connectClaude.revoke_error');
  assert.equal(has('.revoked-pill'), false);
});

test('a refused token leaves the form in place, and a list that fails says so', async (t) => {
  const { find, has, button } = await openTab(t, { refuse: ['mint', 'list'] });
  assert.equal(find('.tokens-list .error-message').textContent, 'connectClaude.list_error');
  button('connectClaude.generate_btn').click();
  await waitFor(() => has('.generate-card .error-message'));
  assert.equal(find('.generate-card .error-message').textContent, 'connectClaude.create_error');
  assert.equal(has('.token-reveal'), false);
});

test('the settings page links straight to the open token section', async (t) => {
  const settings = readFileSync(new URL('../../lib/components/ConnectPersonalProviders.svelte', import.meta.url), 'utf8');
  const query = settings.match(/href="\/my-dashboard(\?[^"]+)"/)[1];
  const { find } = await openTab(t, { query });
  assert.equal(find('details.advanced').open, true);
});

test('the section says how to let the agent act, in plain words', () => {
  const src = readFileSync(new URL('../../lib/components/ConnectClaude.svelte', import.meta.url), 'utf8');
  const markup = src.slice(src.indexOf('</script>'), src.indexOf('<style>'));
  assert.match(markup, /can read, but not act for you\. To let it act, ask it for a power of attorney link/);
  assert.doesNotMatch(markup, /Node\.js|npx|Windows|macOS|mcpServers|pairing|your principal|one click/i);
});
