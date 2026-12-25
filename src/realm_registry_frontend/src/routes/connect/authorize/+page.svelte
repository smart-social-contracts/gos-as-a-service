<!--
  OAuth consent screen for this deployment's ggg-mcp server (Tier 2, install-free).

  Claude (or any MCP client) sends the browser here from the MCP server's
  /authorize endpoint with ?request_id=<id>. We authenticate the human with
  Internet Identity — pinned to the same derivationOrigin as the whole platform
  so the principal matches their realms/credits — and POST a proof of that
  principal (signed with their identity) back to the MCP server, which mints a one-time authorization code
  and hands the browser back to Claude's callback.

  Svelte 4 (the registry frontend is Svelte 4).
-->
<script>
  import { onMount } from 'svelte';
  import { _ } from 'svelte-i18n';
  import { login, getIdentity, getPrincipal, isAuthenticated } from '$lib/auth.js';
  import { requestIdNonce, signProof } from '$lib/read-state-proof.js';
  import { MCP_ORIGIN as MCP_HOST } from '$lib/geister/constants.js';
  import { followRedirect } from '$lib/consent-redirect.js';

  let phase = 'loading'; // loading | error | consent | redirecting
  let errorMsg = '';
  let requestId = '';
  let info = null; // { client_name, redirect_uri_host, requested_scopes, valid_scopes }
  let principal = '';
  let submitting = false;

  onMount(async () => {
    try {
      const params = new URLSearchParams(window.location.search);
      requestId = (params.get('request_id') || '').trim();
      if (!requestId) {
        return fail($_('mcpConsent.no_request', {
          default: 'Missing authorization request. Start the connection from your MCP client.',
        }));
      }

      const res = await fetch(`${MCP_HOST}/oauth/request?request_id=${encodeURIComponent(requestId)}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        return fail(data?.error || $_('mcpConsent.expired', {
          default: 'This authorization request is invalid or has expired. Please try connecting again.',
        }));
      }
      info = data;

      if (await isAuthenticated()) {
        const p = await getPrincipal();
        principal = p ? p.toText() : '';
      }
      phase = 'consent';
    } catch (err) {
      console.error('consent init failed:', err);
      fail($_('mcpConsent.load_error', { default: 'Could not load the authorization request.' }));
    }
  });

  function fail(msg) {
    errorMsg = msg;
    phase = 'error';
  }

  async function signIn() {
    const { principal: p } = await login();
    if (p) principal = p.toText();
  }

  async function decide(approve) {
    if (submitting) return;
    if (approve && !info?.redirect_uri_host) return;
    // A denial acts for nobody, so only an approval needs an identity and its proof.
    let identity = approve ? await getIdentity() : null;
    if (approve && !identity) {
      // The Internet Identity session expired since the page loaded.
      await signIn();
      identity = await getIdentity();
      if (!identity) return;
    }
    submitting = true;
    try {
      const proof = approve ? await signProof(identity, await requestIdNonce(requestId)) : undefined;
      const res = await fetch(`${MCP_HOST}/oauth/consent`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_id: requestId, proof, scope: 'read', approve }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data?.redirect_to) {
        throw new Error(data?.error || `HTTP ${res.status}`);
      }
      phase = 'redirecting';
      if (!followRedirect(data.redirect_to, window.location, info?.redirect_uri_host)) {
        return fail($_('mcpConsent.bad_redirect', {
          default: 'Your client gave a return address this page does not open. Nothing was sent to it.',
        }));
      }
    } catch (err) {
      console.error('consent decision failed:', err);
      fail($_('mcpConsent.submit_error', {
        default: 'Could not complete authorization. Please try again.',
      }));
    } finally {
      submitting = false;
    }
  }
</script>

<svelte:head>
  <title>{$_('mcpConsent.page_title', { default: 'Connect to your Realms account' })}</title>
</svelte:head>

<div class="consent-wrap">
  <div class="card">
    <div class="brand">
      <div class="logo-dot"></div>
      <span>Realms</span>
    </div>

    {#if phase === 'loading'}
      <div class="center muted">
        <span class="spinner"></span>
        {$_('mcpConsent.loading', { default: 'Preparing authorization…' })}
      </div>
    {:else if phase === 'error'}
      <h1>{$_('mcpConsent.error_title', { default: 'Authorization unavailable' })}</h1>
      <div class="error">{errorMsg}</div>
    {:else if phase === 'redirecting'}
      <div class="center muted">
        <span class="spinner"></span>
        {$_('mcpConsent.redirecting', { default: 'Returning you to your client…' })}
      </div>
    {:else}
      <h1>
        {$_('mcpConsent.title', { default: 'Authorize access' })}
      </h1>
      <p class="lead">
        <strong>{info?.client_name || 'An MCP client'}</strong>
        {$_('mcpConsent.lead', {
          default: 'wants read-only access to your Realms account through the Geister assistant.',
        })}
      </p>
      <!-- The client name is whatever the client registered; the host is where approval sends you. -->
      {#if info?.redirect_uri_host}
        <div class="redirect-host">
          <span class="who-label">{$_('mcpConsent.redirect_host', { default: 'After you approve, you return to' })}</span>
          <code title={info.redirect_uri_host}>{info.redirect_uri_host}</code>
          <small>{$_('mcpConsent.redirect_host_hint', {
            default: 'Approve only if you recognise this address.',
          })}</small>
        </div>
      {/if}

      <div class="who">
        {#if principal}
          <div class="who-row">
            <span class="who-label">{$_('mcpConsent.signed_in_as', { default: 'Signed in as' })}</span>
            <code class="principal" title={principal}>{principal}</code>
          </div>
        {:else}
          <p class="muted small">
            {$_('mcpConsent.need_signin', {
              default: 'Sign in with Internet Identity to continue. This binds access to your stable principal.',
            })}
          </p>
          <button class="ii-btn" on:click={signIn} disabled={submitting}>
            {$_('mcpConsent.signin_btn', { default: 'Sign in with Internet Identity' })}
          </button>
        {/if}
      </div>

      {#if principal}
        <div class="scope">
          <strong>{$_('mcpConsent.scope_read', { default: 'Read-only' })}</strong>
          <small>{$_('mcpConsent.readonly_desc', {
            default: 'It can view realms, proposals, credits and balances. It cannot vote, submit proposals, deploy or move funds.',
          })}</small>
          <small>{$_('mcpConsent.prepare_desc', {
            default: 'It can also prepare a new realm for you to approve and pay for.',
          })}</small>
          <small>{$_('mcpConsent.poa_desc', {
            default: 'If you later want it to act for you in a realm, grant it power of attorney there (menu → Power of attorney): you choose what it may do and how long it lasts, and you can revoke it any time.',
          })}</small>
          <small>{$_('mcpConsent.approvals_desc', {
            default: 'Some acts it prepares wait for your tap in the realm.',
          })}</small>
        </div>
      {/if}

      <div class="actions">
        <button class="deny" on:click={() => decide(false)} disabled={submitting}>
          {$_('mcpConsent.deny', { default: 'Deny' })}
        </button>
        <button class="approve" on:click={() => decide(true)} disabled={submitting || !principal || !info?.redirect_uri_host}>
          {#if submitting}
            <span class="spinner small-spin"></span>
          {:else}
            {$_('mcpConsent.approve', { default: 'Approve' })}
          {/if}
        </button>
      </div>

      <p class="footnote">
        {$_('mcpConsent.footnote', {
          default: 'You can revoke this access any time from your dashboard → Connect an AI agent.',
        })}
      </p>
    {/if}
  </div>
</div>

<style>
  .consent-wrap {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 1.5rem;
    background: #fafafa;
  }
  .card {
    width: 100%;
    max-width: 440px;
    background: #fff;
    border: 1px solid #ededed;
    border-radius: 1rem;
    padding: 1.75rem;
    box-shadow: 0 8px 30px rgba(0, 0, 0, 0.06);
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-weight: 700;
    color: #171717;
    margin-bottom: 1.25rem;
  }
  .logo-dot {
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: linear-gradient(135deg, #6366f1, #a855f7);
  }
  h1 {
    font-size: 1.25rem;
    font-weight: 700;
    color: #171717;
    margin: 0 0 0.5rem;
  }
  .lead {
    color: #525252;
    font-size: 0.9rem;
    line-height: 1.5;
    margin: 0 0 1.25rem;
  }
  .redirect-host {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    border: 1px solid #f59e0b;
    background: #fffbeb;
    border-radius: 0.6rem;
    padding: 0.7rem 0.8rem;
    margin: 0 0 1.25rem;
  }
  .redirect-host code {
    font-family: ui-monospace, monospace;
    font-size: 1rem;
    font-weight: 700;
    color: #111;
    word-break: break-all;
  }
  .redirect-host small {
    font-size: 0.78rem;
    color: #525252;
  }
  .who {
    background: #f7f7f8;
    border-radius: 0.75rem;
    padding: 1rem;
    margin-bottom: 1.25rem;
  }
  .who-row {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
  }
  .who-label {
    font-size: 0.75rem;
    color: #737373;
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }
  .principal {
    font-family: ui-monospace, monospace;
    font-size: 0.78rem;
    color: #111;
    word-break: break-all;
    background: #fff;
    border: 1px solid #eee;
    border-radius: 0.4rem;
    padding: 0.45rem 0.55rem;
  }
  .ii-btn {
    margin-top: 0.5rem;
    width: 100%;
    background: #171717;
    color: #fff;
    border: none;
    border-radius: 0.6rem;
    padding: 0.7rem 1rem;
    font-size: 0.9rem;
    font-weight: 600;
    cursor: pointer;
  }
  .ii-btn:hover:not(:disabled) { background: #404040; }

  .scope {
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    border: 1px solid #6366f1;
    background: #f5f4ff;
    border-radius: 0.6rem;
    padding: 0.7rem 0.8rem;
    margin: 0 0 1rem;
  }
  .scope strong {
    font-size: 0.88rem;
    color: #171717;
  }
  .scope small {
    font-size: 0.78rem;
    color: #525252;
    line-height: 1.4;
  }

  .actions {
    display: flex;
    gap: 0.75rem;
  }
  .actions button {
    flex: 1;
    min-height: 44px;
    border-radius: 0.6rem;
    font-size: 0.9rem;
    font-weight: 600;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  .deny {
    background: #fff;
    border: 1px solid #e5e5e5;
    color: #404040;
  }
  .deny:hover:not(:disabled) { background: #f5f5f5; }
  .approve {
    background: #6366f1;
    border: none;
    color: #fff;
  }
  .approve:hover:not(:disabled) { background: #4f46e5; }
  .approve:disabled,
  .deny:disabled { opacity: 0.6; cursor: not-allowed; }

  .footnote {
    font-size: 0.75rem;
    color: #a3a3a3;
    margin: 1rem 0 0;
    text-align: center;
  }

  .center {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.6rem;
    padding: 2rem 0;
  }
  .muted { color: #737373; font-size: 0.9rem; }
  .small { font-size: 0.82rem; }
  .error {
    background: #fee2e2;
    color: #b91c1c;
    border-radius: 0.6rem;
    padding: 0.85rem 1rem;
    font-size: 0.85rem;
    line-height: 1.45;
  }
  .spinner {
    width: 20px;
    height: 20px;
    border: 2px solid #e5e5e5;
    border-top-color: #6366f1;
    border-radius: 50%;
    animation: spin 0.9s linear infinite;
  }
  .small-spin {
    width: 18px;
    height: 18px;
    border-top-color: #fff;
    border-color: rgba(255, 255, 255, 0.35);
    border-top-color: #fff;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
</style>
