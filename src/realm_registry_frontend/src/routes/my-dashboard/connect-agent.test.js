/** The "Connect an AI agent" tab: one link to paste, and a token only for an agent that cannot sign in through a browser. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mountDashboard, waitFor } from './dashboard-harness.js';

const TOKEN = 'rgmcp_test-token';

/** Opens the tab; `answers` maps a token operation to the server's answer, and `calls` keeps what was sent. */
async function openTab(t, answers = {}) {
  const calls = [];
  const tokens = [];
  t.mock.method(globalThis, 'fetch', async (url, { body }) => {
    const sent = JSON.parse(body);
    calls.push({ path: new URL(url).pathname, ...sent });
    if (answers[sent.nonce]) return answers[sent.nonce];
    if (sent.nonce === 'mint') {
      tokens.push({ id: 7, label: sent.label, scope: 'full', created_at: '2026-12-27T10:00:00Z', expires_at: 'soon' });
      return Response.json({ success: true, token: TOKEN });
    }
    if (sent.nonce === 'revoke') tokens[0].revoked = true;
    return Response.json({ tokens });
  });
  const { document, navigator } = await mountDashboard(t, { jobs: [], call: async () => ({ Err: 'none' }), identity: {} });
  const button = (key) => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === key);
  await waitFor(() => button('dashboard.connect_tab'));
  button('dashboard.connect_tab').click();
  await waitFor(() => document.querySelector('.tokens-list .empty, .tokens-list .error-message'));
  return { document, navigator, button, calls };
}

test('the link comes first, and tokens stay folded away with no choice of access or system', async (t) => {
  const { document } = await openTab(t);
  assert.match(document.querySelector('.link-card code').textContent, /^https:\/\/.+\/mcp$/);
  const advanced = document.querySelector('details.advanced');
  assert.equal(advanced.open, false);
  assert.ok(advanced.querySelector('.generate-card') && advanced.querySelector('.tokens-list'));
  assert.equal(document.querySelectorAll('.connect-section select, .os-toggle').length, 0);
});

test('a new token takes the place of the form until the member is done, and can be copied and revoked', async (t) => {
  const { document, navigator, button, calls } = await openTab(t);
  const label = document.querySelector('.generate-card input[type="text"]');
  label.value = ' My agent ';
  label.dispatchEvent(new document.defaultView.Event('input'));
  button('connectClaude.generate_btn').click();
  await waitFor(() => document.querySelector('.token-item'));

  const mint = calls.find((c) => c.nonce === 'mint');
  assert.deepEqual(mint, { path: '/api/mcp/tokens', nonce: 'mint', proof: 'proof', label: 'My agent', ttl_days: 30 });
  assert.equal(document.querySelector('.token-reveal code').textContent, TOKEN);
  assert.equal(document.querySelector('.generate-card'), null);
  assert.doesNotMatch(document.querySelector('.token-item').textContent, /full/);

  document.querySelector('.token-reveal .copy-btn').click();
  await waitFor(() => button('connectClaude.copied'));
  assert.equal(await navigator.clipboard.readText(), TOKEN);

  button('connectClaude.done').click();
  await waitFor(() => document.querySelector('.generate-card'));
  assert.equal(document.querySelector('.token-reveal'), null);

  button('connectClaude.revoke_btn').click();
  await waitFor(() => document.querySelector('.revoked-pill'));
  assert.equal(calls.find((c) => c.nonce === 'revoke').path, '/api/mcp/tokens/7/revoke');
  assert.equal(button('connectClaude.revoke_btn'), undefined);
});

test('a refused token leaves the form in place with the error', async (t) => {
  const { document, button } = await openTab(t, { mint: Response.json({ error: 'no' }, { status: 429 }) });
  button('connectClaude.generate_btn').click();
  await waitFor(() => document.querySelector('.generate-card .error-message'));
  assert.equal(document.querySelector('.generate-card .error-message').textContent, 'connectClaude.create_error');
  assert.equal(document.querySelector('.token-reveal'), null);
});

test('tokens that cannot be listed say so', async (t) => {
  const { document } = await openTab(t, { list: Response.json({}, { status: 500 }) });
  assert.equal(document.querySelector('.tokens-list .error-message').textContent, 'connectClaude.list_error');
});

test('the section says the agent only reads and how to let it act, in plain words', () => {
  const src = readFileSync(new URL('../../lib/components/ConnectClaude.svelte', import.meta.url), 'utf8');
  const markup = src.slice(src.indexOf('</script>'), src.indexOf('<style>'));
  assert.match(markup, /can only read\. To let it act for you, ask it for a power of attorney link/);
  assert.doesNotMatch(markup, /Node\.js|npx|Windows|macOS|mcpServers|pairing|your principal|one click/i);
});
