/** The "Connect an AI agent" tab: one link to paste, and a token only for an agent that cannot sign in through a browser. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mountDashboard, mountPage, PRINCIPAL, waitFor } from './dashboard-harness.js';

const TOKEN = 'rgmcp_test-token';
const REFUSED = () => Response.json({ error: 'no' }, { status: 429 });

/** Opens the tab; `refuse` names the token operations the server turns down, and `calls` keeps what was sent. */
async function openTab(t, { refuse = [], query = '?tab=connect', allowed, tokens = [] } = {}) {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, { body }) => {
    const sent = JSON.parse(body);
    calls.push({ url: String(url), ...sent });
    if (refuse.includes(sent.nonce)) return REFUSED();
    if (sent.nonce === 'mint') {
      if (allowed === false) return Response.json({ error: 'no', allowed }, { status: 403 });
      tokens.push({ id: 7, label: sent.label, scope: 'full', created_at: '2026-12-27T10:00:00Z', expires_at: 'soon' });
      return Response.json({ success: true, token: TOKEN });
    }
    if (sent.nonce === 'revoke') tokens[0].revoked = true;
    return Response.json({ tokens, allowed });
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
  await waitFor(() => has('.tokens-list .empty') || has('.tokens-list .error-message') || has('.ask-for-access'));
  return { document, clipboard: window.navigator.clipboard, find, has, button, type, calls };
}

test('the link comes first and copies; tokens stay folded away, with no choice of access or system', async (t) => {
  const { document, clipboard, find, has, button } = await openTab(t);
  const link = find('.link-card code').textContent;
  assert.match(link, /^https:\/\/.+\/mcp$/);
  find('.link-card .copy-btn').click();
  await waitFor(() => button('connectAgent.copied'));
  assert.equal(await clipboard.readText(), link);
  assert.equal(find('details.advanced').open, false);
  assert.ok(has('details .generate-card') && has('details .tokens-list'));
  assert.equal(document.querySelectorAll('.connect-section select, .os-toggle').length, 0);
});

test('a new token comes from the server of the link, and takes the place of the form until the member is done', async (t) => {
  const { document, clipboard, find, has, button, type, calls } = await openTab(t);
  type('.generate-card input[type="text"]', ' My agent ');
  type('.generate-card input[type="number"]', '7');
  button('connectAgent.generate_btn').click();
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
  await waitFor(() => button('connectAgent.copied'));
  assert.equal(await clipboard.readText(), TOKEN);

  button('connectAgent.done').click();
  await waitFor(() => has('.generate-card'));
  assert.equal(has('.token-reveal'), false);
  await waitFor(() => document.activeElement === find('.panel'));
  assert.ok(document.activeElement === find('.panel'), 'the focus is not on the form');
  assert.equal(find('.generate-card input[type="number"]').value, '30');

  button('connectAgent.revoke_btn').click();
  await waitFor(() => has('.revoked-pill'));
  assert.equal(calls.find((c) => c.nonce === 'revoke').url, `${api}/7/revoke`);
  assert.equal(button('connectAgent.revoke_btn') === undefined, true);
});

test('what the server refuses is said where the member asked for it', async (t) => {
  const { find, has, button } = await openTab(t, { refuse: ['revoke'] });
  button('connectAgent.generate_btn').click();
  await waitFor(() => has('.token-item'));
  button('connectAgent.revoke_btn').click();
  await waitFor(() => has('.tokens-list .error-message'));
  assert.equal(find('.tokens-list .error-message').textContent, 'connectAgent.revoke_error');
  assert.equal(has('.revoked-pill'), false);
});

test('a refused token leaves the form in place, and a list that fails says so', async (t) => {
  const { find, has, button } = await openTab(t, { refuse: ['mint', 'list'] });
  assert.equal(find('.tokens-list .error-message').textContent, 'connectAgent.list_error');
  button('connectAgent.generate_btn').click();
  await waitFor(() => has('.generate-card .error-message'));
  assert.equal(find('.generate-card .error-message').textContent, 'connectAgent.create_error');
  assert.equal(has('.token-reveal'), false);
});

/** The box tells the user how to ask, with an email that is ready to send. */
function assertAsksForAccess(find) {
  const mail = new URL(find('.ask-for-access a').getAttribute('href'));
  assert.equal(mail.protocol + mail.pathname, 'mailto:contact@realmsgos.org');
  assert.equal(mail.searchParams.get('subject'), 'aiAccess.subject');
  assert.equal(mail.searchParams.get('body'), `aiAccess.body\r\n\r\n${PRINCIPAL}`);
  const shown = find('.ask-for-access').textContent;
  for (const text of ['aiAccess.text', 'contact@realmsgos.org', PRINCIPAL]) assert.ok(shown.includes(text), text);
}

test('a user who is not approved in the alpha sees how to ask by email, and no link or token form', async (t) => {
  const { find, has } = await openTab(t, { allowed: false });
  assertAsksForAccess(find);
  assert.equal(has('.link-card') || has('details.advanced'), false);
});

test('a user whose approval was taken back can still revoke a token, but not make one', async (t) => {
  const { has, button, calls } = await openTab(t, { allowed: false, tokens: [{ id: 7, label: 'Old' }] });
  assert.equal(has('.ask-for-access') && !has('.generate-card'), true);
  button('connectAgent.revoke_btn').click();
  await waitFor(() => has('.revoked-pill'));
  assert.match(calls.find((c) => c.nonce === 'revoke').url, /\/7\/revoke$/);
});

test('a user who is not approved sees how to ask when the list failed and a new token is refused', async (t) => {
  const { find, has, button } = await openTab(t, { allowed: false, refuse: ['list'] });
  button('connectAgent.generate_btn').click();
  await waitFor(() => has('.ask-for-access'));
  assertAsksForAccess(find);
  assert.equal(find('.tokens-list .error-message').textContent, 'connectAgent.list_error');
});

test('a server that never answers does not keep the link from the user', async (t) => {
  t.mock.method(globalThis, 'fetch', () => new Promise(() => {}));
  const wait = globalThis.setTimeout;
  t.mock.method(globalThis, 'setTimeout', (run, ms, ...args) => wait(run, ms === 8000 ? 50 : ms, ...args));
  const { document } = await mountDashboard(t, { jobs: [], call: async () => null, identity: {}, query: '?tab=connect' });
  await waitFor(() => document.querySelector('.link-card') !== null);
  assert.equal(document.querySelector('.link-card') !== null, true);
});

test('an approved user, and everyone on a server open to all, sees the link', async (t) => {
  const { has } = await openTab(t, { allowed: true });
  assert.equal(has('.link-card') && !has('.ask-for-access'), true);
});

test('the approval page tells a user who is not approved how to ask, and sends the browser nowhere', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url, options) =>
    options
      ? Response.json({ error: 'You are not on the whitelist', allowed: false }, { status: 403 })
      : Response.json({ client_name: 'Claude', redirect_uri_host: 'claude.ai' }),
  );
  const { window } = await mountPage(t, '/connect/authorize?request_id=req-1', { call: async () => null, identity: {} });
  const { document, location } = window;
  const find = (selector) => document.querySelector(selector);
  await waitFor(() => find('.approve') && !find('.approve').disabled);
  const before = location.href;
  find('.approve').click();
  await waitFor(() => find('.ask-for-access') !== null);
  assertAsksForAccess(find);
  assert.equal(find('.approve') === null && location.href === before, true);
});

test('the settings page links straight to the open token section', async (t) => {
  const settings = readFileSync(new URL('../../lib/components/ConnectPersonalProviders.svelte', import.meta.url), 'utf8');
  const query = settings.match(/href="\/my-dashboard(\?[^"]+)"/)[1];
  const { find } = await openTab(t, { query });
  assert.equal(find('details.advanced').open, true);
});

test('the section says how to let the agent act, in plain words', () => {
  const { connectAgent } = JSON.parse(readFileSync(new URL('../../lib/i18n/locales/en.json', import.meta.url), 'utf8'));
  const texts = Object.values(connectAgent).join('\n');
  assert.match(texts, /can read, but not act for you\. To let it act, ask it for a power of attorney link/);
  assert.doesNotMatch(texts, /Node\.js|npx|Windows|macOS|mcpServers|pairing|your principal|one click/i);
});
