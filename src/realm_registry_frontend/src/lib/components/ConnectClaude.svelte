<!--
  Connect personal assistants — self-service MCP pairing tokens (issue #233 follow-up).

  Lets the Internet-Identity-authenticated user mint a personal pairing token
  for the Geister MCP server, so they can drive their realms from their own
  AI agent (any MCP client). The token is bound to their
  stable principal (the same one the platform sees thanks to the II
  derivationOrigin setup).

  Svelte 4 (the registry frontend is Svelte 4).
-->
<script>
  import { DEFAULT_TOKEN_TTL_DAYS, MAX_TOKEN_TTL_DAYS, tokenTtlDays } from '$lib/token-ttl.js';
  import { onMount, tick } from 'svelte';
  import { _ } from 'svelte-i18n';

  import { getIdentity } from '$lib/auth.js';
  import { MCP_ORIGIN, MCP_URL } from '$lib/geister/constants.js';
  import { proveChallenge } from '$lib/read-state-proof.js';

  /** The user's IC principal as text (passed from the dashboard page). */
  export let principal = '';
  /** Open the token section at once (the settings page links to it). */
  export let showTokens = false;

  let tokens = [];
  let loadingList = true;
  let listError = '';
  let revokeError = '';

  // New-token form
  let label = '';
  let ttlDays = String(DEFAULT_TOKEN_TTL_DAYS);
  let creating = false;
  let createError = '';

  // The freshly minted token — shown exactly once.
  let newToken = '';
  let copied = '';
  let copiedTimer;
  let panel;

  onMount(() => {
    if (principal) loadTokens();
    else loadingList = false;
  });

  /**
   * POST to a token route. The server acts for the principal the proof shows, and each call
   * needs a challenge of its own, issued for the `operation` (mint, list or revoke) it authorizes.
   */
  async function postProven(operation, path, body = {}) {
    const identity = await getIdentity();
    if (!identity) throw new Error('not signed in');
    const { nonce, proof } = await proveChallenge(identity, `${MCP_ORIGIN}/api/mcp/challenge?operation=${operation}`);
    return fetch(`${MCP_ORIGIN}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ nonce, proof, ...body }),
    });
  }

  async function loadTokens() {
    loadingList = true;
    listError = '';
    try {
      const res = await postProven('list', '/api/mcp/tokens/list');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      tokens = Array.isArray(data?.tokens) ? data.tokens : [];
    } catch (err) {
      console.error('Failed to load MCP tokens:', err);
      listError = $_('connectClaude.list_error', {
        default: 'Could not load your tokens. Please try again shortly.',
      });
      tokens = [];
    } finally {
      loadingList = false;
    }
  }

  async function createToken() {
    if (!principal || creating) return;
    creating = true;
    createError = '';
    newToken = '';
    try {
      const body = { label: label.trim() };
      // Every token ends: the days asked for, else 30 (the server caps them).
      body.ttl_days = tokenTtlDays(ttlDays);

      const res = await postProven('mint', '/api/mcp/tokens', body);
      const data = await res.json();
      if (!res.ok || !data?.success) {
        throw new Error(data?.error || `HTTP ${res.status}`);
      }
      label = '';
      ttlDays = String(DEFAULT_TOKEN_TTL_DAYS);
      await showInPanel(data.token);
      await loadTokens();
    } catch (err) {
      console.error('Failed to mint MCP token:', err);
      createError = $_('connectClaude.create_error', {
        default: 'Could not generate a token. Please try again.',
      });
    } finally {
      creating = false;
    }
  }

  /** Swaps the form and the new token, and takes the keyboard and screen reader along. */
  async function showInPanel(token) {
    newToken = token;
    await tick();
    panel?.focus();
  }

  async function revokeToken(id) {
    revokeError = '';
    try {
      const res = await postProven('revoke', `/api/mcp/tokens/${id}/revoke`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await loadTokens();
    } catch (err) {
      console.error('Failed to revoke MCP token:', err);
      revokeError = $_('connectClaude.revoke_error', { default: 'Could not revoke the token, so it still works. Please try again.' });
    }
  }

  async function copy(text, which) {
    try {
      await navigator.clipboard.writeText(text);
      copied = which;
      clearTimeout(copiedTimer);
      copiedTimer = setTimeout(() => (copied = ''), 1800);
    } catch (err) {
      console.error('Clipboard write failed:', err);
    }
  }

  function formatDate(value) {
    if (!value) return '';
    const parsed = Date.parse(value);
    return Number.isNaN(parsed) ? value : new Date(parsed).toLocaleString();
  }
</script>

<div class="connect-section">
  <div class="intro">
    <h3>{$_('connectClaude.title', { default: 'Connect an AI agent' })}</h3>
    <p>
      {$_('connectClaude.intro', {
        default: 'Use your realms from your own AI agent. Only connect one you trust.',
      })}
    </p>
  </div>

  <div class="link-card">
    <h4>{$_('connectClaude.oauth_title', { default: 'Connect with a link' })}</h4>
    <div class="copy-row">
      <code>{MCP_URL}</code>
      <button class="copy-btn" on:click={() => copy(MCP_URL, 'url')}>
        {copied === 'url' ? $_('connectClaude.copied', { default: 'Copied' }) : $_('connectClaude.copy', { default: 'Copy' })}
      </button>
    </div>
    <ol class="steps">
      <li>{$_('connectClaude.oauth_step1', { default: 'In your AI agent: Settings → Connectors → add a custom connector.' })}</li>
      <li>{$_('connectClaude.oauth_step2', { default: 'Paste the link above and continue.' })}</li>
      <li>{$_('connectClaude.oauth_step3', { default: 'Sign in with Internet Identity and approve read-only access.' })}</li>
    </ol>
    <p class="access-note">
      {$_('connectClaude.access_note', {
        default:
          'Your AI agent can read, but not act for you. To let it act, ask it for a power of attorney link and approve it in your realm.',
      })}
    </p>
  </div>

  <details class="advanced" open={showTokens}>
    <summary>{$_('connectClaude.alt_label', { default: "My AI agent can't sign in through a browser" })}</summary>
    {#if !principal}
      <div class="notice">{$_('connectClaude.signin', { default: 'Sign in to manage access tokens.' })}</div>
    {:else}
      <div class="panel" tabindex="-1" bind:this={panel}>
        {#if newToken}
          <div class="token-reveal">
            <strong>{$_('connectClaude.copy_now', { default: 'Copy this token now — it won\'t be shown again.' })}</strong>
            <div class="copy-row">
              <code>{newToken}</code>
              <button class="copy-btn" on:click={() => copy(newToken, 'token')}>
                {copied === 'token' ? $_('connectClaude.copied', { default: 'Copied' }) : $_('connectClaude.copy', { default: 'Copy' })}
              </button>
            </div>
            <p>
              {$_('connectClaude.token_hint', {
                default:
                  'In your AI agent, add the link above and give this token as its bearer token. If it asks for a header, use “Authorization: Bearer” followed by the token.',
              })}
            </p>
            <button class="primary-btn" on:click={() => showInPanel('')}>{$_('connectClaude.done', { default: 'Done' })}</button>
          </div>
        {:else}
          <div class="generate-card">
            <h4>{$_('connectClaude.generate', { default: 'Generate a token' })}</h4>
            <div class="form-row">
              <label>
                <span class="field-label">{$_('connectClaude.label', { default: 'Label' })}</span>
                <input
                  type="text"
                  bind:value={label}
                  placeholder={$_('connectClaude.label_ph', { default: 'e.g. My AI agent' })}
                  disabled={creating}
                />
              </label>
              <label class="ttl">
                <span class="field-label">{$_('connectClaude.expiry', { default: 'Expires (days)' })}</span>
                <input type="number" min="1" max={MAX_TOKEN_TTL_DAYS} bind:value={ttlDays} placeholder={String(DEFAULT_TOKEN_TTL_DAYS)} disabled={creating} />
              </label>
            </div>

            {#if createError}<div class="error-message">{createError}</div>{/if}

            <button class="primary-btn" on:click={createToken} disabled={creating}>
              {#if creating}
                <span class="btn-spinner"></span>
              {:else}
                {$_('connectClaude.generate_btn', { default: 'Generate token' })}
              {/if}
            </button>
          </div>
        {/if}
      </div>

      <!-- Existing tokens -->
      <div class="tokens-list">
        <h4>{$_('connectClaude.your_tokens', { default: 'Your tokens' })}</h4>
        {#if revokeError}<div class="error-message">{revokeError}</div>{/if}
        {#if loadingList}
          <div class="loading-placeholder"></div>
        {:else if listError}
          <div class="error-message">{listError}</div>
        {:else if tokens.length === 0}
          <div class="empty">{$_('connectClaude.no_tokens', { default: 'No tokens yet.' })}</div>
        {:else}
          <ul>
            {#each tokens as t (t.id)}
              <li class="token-item" class:revoked={t.revoked}>
                <div class="token-meta">
                  <span class="token-label">
                    {t.label || $_('connectClaude.untitled', { default: 'Untitled' })}
                    {#if t.revoked}<span class="revoked-pill">{$_('connectClaude.revoked', { default: 'revoked' })}</span>{/if}
                  </span>
                  <span class="token-sub">
                    {$_('connectClaude.created', { default: 'Created' })} {formatDate(t.created_at)}
                    {#if t.last_used_at}· {$_('connectClaude.last_used', { default: 'last used' })} {formatDate(t.last_used_at)}{/if}
                    {#if t.expires_at}· {$_('connectClaude.expires', { default: 'expires' })} {formatDate(t.expires_at)}{/if}
                  </span>
                </div>
                {#if !t.revoked}
                  <button class="revoke-btn" on:click={() => revokeToken(t.id)}>
                    {$_('connectClaude.revoke_btn', { default: 'Revoke' })}
                  </button>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    {/if}
  </details>
</div>

<style>
  .connect-section {
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
  }

  .intro h3 {
    font-size: 1.125rem;
    font-weight: 600;
    color: #171717;
    margin: 0 0 0.5rem 0;
  }
  .intro p {
    color: #525252;
    font-size: 0.875rem;
    margin: 0;
    line-height: 1.5;
  }

  .notice {
    background: #f5f5f5;
    color: #525252;
    padding: 1rem;
    border-radius: 0.5rem;
    font-size: 0.875rem;
  }

  .link-card {
    border: 1px solid #ddd6fe;
    background: #f5f4ff;
    border-radius: 1rem;
    padding: 1.5rem;
  }
  .link-card h4 {
    font-size: 1rem;
    font-weight: 600;
    color: #171717;
    margin: 0 0 0.75rem;
  }
  .copy-row {
    display: flex;
    gap: 0.5rem;
    align-items: center;
    margin-bottom: 0.75rem;
  }
  .copy-row code {
    flex: 1;
    min-width: 0;
    background: #fff;
    border: 1px solid #ddd6fe;
    border-radius: 0.5rem;
    padding: 0.6rem 0.75rem;
    font-family: ui-monospace, monospace;
    font-size: 0.82rem;
    color: #171717;
    word-break: break-all;
  }
  .steps {
    margin: 0;
    padding-left: 1.1rem;
    color: #525252;
    font-size: 0.82rem;
    line-height: 1.6;
  }

  .access-note {
    margin: 0.75rem 0 0;
    padding-top: 0.75rem;
    border-top: 1px solid #ddd6fe;
    color: #171717;
    font-size: 0.875rem;
    line-height: 1.5;
  }

  .advanced summary {
    color: #525252;
    font-size: 0.875rem;
    cursor: pointer;
  }
  .advanced > div {
    margin-top: 1rem;
  }

  .generate-card {
    background: #f5f5f5;
    border-radius: 1rem;
    padding: 1.5rem;
  }
  .generate-card h4 {
    font-size: 1rem;
    font-weight: 600;
    color: #171717;
    margin: 0 0 1rem 0;
  }

  .form-row {
    display: flex;
    gap: 1rem;
    flex-wrap: wrap;
  }
  .form-row label {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    flex: 1;
    min-width: 160px;
  }
  .form-row label.ttl {
    flex: 0 0 120px;
    min-width: 120px;
  }
  .field-label {
    font-size: 0.8rem;
    font-weight: 500;
    color: #171717;
  }
  .form-row input {
    height: 40px;
    border: 1px solid #e5e5e5;
    border-radius: 0.5rem;
    padding: 0 0.75rem;
    font-size: 0.9rem;
    background: #fff;
    color: #171717;
  }
  .form-row input:focus {
    outline: none;
    border-color: #171717;
  }

  .primary-btn {
    margin-top: 1rem;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 42px;
    padding: 0 1.5rem;
    background: #171717;
    color: #fff;
    border: none;
    border-radius: 0.5rem;
    font-size: 0.9rem;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.15s ease;
  }
  .primary-btn:hover:not(:disabled) {
    background: #404040;
  }
  .primary-btn:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .token-reveal {
    background: #ecfdf5;
    border: 1px solid #a7f3d0;
    border-radius: 1rem;
    padding: 1.25rem;
  }
  .panel:focus {
    outline: none;
  }
  .token-reveal strong {
    display: block;
    color: #065f46;
    font-size: 0.875rem;
    margin-bottom: 0.75rem;
  }
  .token-reveal p {
    color: #525252;
    font-size: 0.82rem;
    line-height: 1.5;
    margin: 0;
  }
  .copy-btn {
    background: #059669;
    color: #fff;
    border: none;
    border-radius: 0.5rem;
    padding: 0 0.9rem;
    height: 38px;
    font-size: 0.8rem;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }
  .copy-btn:hover {
    background: #047857;
  }

  .revoked-pill {
    margin-left: 0.4rem;
    padding: 0.1rem 0.5rem;
    border-radius: 1rem;
    font-size: 0.7rem;
    background: #f5f5f5;
    color: #737373;
  }

  .tokens-list h4 {
    font-size: 1rem;
    font-weight: 600;
    color: #171717;
    margin: 0 0 1rem 0;
  }
  .tokens-list ul {
    list-style: none;
    padding: 0;
    margin: 0;
  }
  .token-item {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    padding: 0.85rem 0;
    border-bottom: 1px solid #f0f0f0;
  }
  .token-item:last-child {
    border-bottom: none;
  }
  .token-item.revoked {
    opacity: 0.55;
  }
  .token-meta {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-width: 0;
  }
  .token-label {
    font-weight: 600;
    color: #171717;
    font-size: 0.9rem;
  }
  .token-sub {
    font-size: 0.75rem;
    color: #737373;
  }
  .revoke-btn {
    background: none;
    border: 1px solid #e5e5e5;
    color: #b91c1c;
    border-radius: 0.5rem;
    padding: 0.4rem 0.8rem;
    font-size: 0.8rem;
    font-weight: 500;
    cursor: pointer;
    flex-shrink: 0;
  }
  .revoke-btn:hover {
    background: #fef2f2;
    border-color: #fecaca;
  }

  .empty {
    color: #737373;
    font-size: 0.875rem;
    padding: 0.5rem 0;
  }
  .error-message {
    background: #fee2e2;
    color: #dc2626;
    padding: 0.75rem 1rem;
    border-radius: 0.5rem;
    font-size: 0.85rem;
  }
  .loading-placeholder {
    height: 60px;
    background: #f5f5f5;
    border-radius: 0.5rem;
    animation: pulse 1.5s ease-in-out infinite;
  }
  @keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.5; }
  }
  .btn-spinner {
    width: 18px;
    height: 18px;
    border: 2px solid rgba(255, 255, 255, 0.3);
    border-top-color: #fff;
    border-radius: 50%;
    animation: spin 1s linear infinite;
  }
  @keyframes spin {
    to { transform: rotate(360deg); }
  }

  @media (max-width: 640px) {
    .form-row label,
    .form-row label.ttl {
      flex: 1 1 100%;
      min-width: 0;
    }
  }
</style>
