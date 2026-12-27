<!--
  Connect your own AI agent (any MCP client) via the existing Geister MCP URL.
  Built-in Geister chat is unchanged and stays available unconnected.
-->
<script>
  import { createEventDispatcher } from 'svelte';
  import { _ } from 'svelte-i18n';
  import { MCP_URL } from '$lib/geister/constants.js';
  import { PERSONAL_PROVIDERS } from '$lib/geister/assistant-providers.js';
  import {
    loadPrefs,
    markProviderConnected,
    markProviderDisconnected,
  } from '$lib/geister/assistant-prefs.js';

  /** @type {'panel' | 'settings'} */
  export let variant = 'panel';
  export let showDismiss = false;

  const dispatch = createEventDispatcher();

  const selected = PERSONAL_PROVIDERS[0];
  /** @type {import('$lib/geister/assistant-providers.js').PersonalProviderId[]} */
  let connectedProviders = loadPrefs().connectedProviders;
  let copiedUrl = false;

  function refreshConnected() {
    connectedProviders = loadPrefs().connectedProviders;
  }

  function isConnected(id) {
    return connectedProviders.includes(id);
  }

  async function copyUrl() {
    try {
      await navigator.clipboard.writeText(MCP_URL);
      copiedUrl = true;
      setTimeout(() => {
        copiedUrl = false;
      }, 1800);
    } catch (err) {
      console.warn('[connect providers] clipboard failed:', err);
    }
  }

  function markConnected() {
    if (!selected) return;
    connectedProviders = markProviderConnected(selected.id);
    dispatch('connected', { id: selected.id });
  }

  function toggleConnected(id) {
    if (isConnected(id)) {
      connectedProviders = markProviderDisconnected(id);
    } else {
      connectedProviders = markProviderConnected(id);
    }
    dispatch('connected', { id, connected: isConnected(id) });
    refreshConnected();
  }

  function dismiss() {
    dispatch('dismiss');
  }
</script>

<div class="connect-card" class:panel={variant === 'panel'} class:settings={variant === 'settings'}>
  <div class="connect-head">
    {#if variant === 'panel'}
      <h3 class="connect-title">
        {$_('assistant.connect_title', { default: 'Connect your AI agent' })}
      </h3>
    {/if}
    <p class="connect-lead">
      {$_('assistant.connect_lead', {
        default:
          "Your own AI agent is generally smarter and knows more about you than this built-in helper. To connect it with Realms GOS, set the following MCP link in its settings.",
      })}
    </p>
  </div>

  {#if variant === 'panel'}
    <div class="url-row">
      <code class="url-value">{MCP_URL}</code>
      <button type="button" class="copy-btn" on:click={copyUrl}>
        {copiedUrl
          ? $_('assistant.copied', { default: 'Copied' })
          : $_('assistant.copy', { default: 'Copy' })}
      </button>
    </div>
  {:else}
      <div class="connect-detail">
        <p class="connect-detail-lead">
          {$_('assistant.connect_detail', {
            default: 'Add this Realms MCP URL as a custom connector in your AI agent. It opens a browser, you sign in with Internet Identity, and approve access.',
          })}
        </p>
        <div class="url-row">
          <code class="url-value">{MCP_URL}</code>
          <button type="button" class="copy-btn" on:click={copyUrl}>
            {copiedUrl
              ? $_('assistant.copied', { default: 'Copied' })
              : $_('assistant.copy', { default: 'Copy' })}
          </button>
        </div>
        <ol class="steps">
          {#each selected.stepDefaults as step, i (i)}
            <li>
              {$_(`assistant.connect_agent_step${i + 1}`, { default: step })}
            </li>
          {/each}
        </ol>
        <div class="detail-actions">
          {#if isConnected(selected.id)}
            <button type="button" class="text-btn" on:click={() => toggleConnected(selected.id)}>
              {$_('assistant.connect_unmark', { default: 'Unmark my AI agent' })}
            </button>
          {:else}
            <button type="button" class="primary-btn" on:click={markConnected}>
              {$_('assistant.connect_mark', { default: "I've connected my AI agent" })}
            </button>
          {/if}
          <a class="text-link" href="/my-dashboard?tab=connect">
            {$_('assistant.connect_tokens', { default: "My AI agent can't sign in through a browser" })}
          </a>
        </div>
      </div>

    <p class="connect-footnote">
      {$_('assistant.connect_footnote', {
        default: 'The built-in assistant stays available here without connecting anything.',
      })}
    </p>
  {/if}

  {#if showDismiss}
    <button type="button" class="dismiss-btn" on:click={dismiss}>
      {$_('assistant.connect_not_now', { default: 'Not now — use the built-in assistant' })}
    </button>
  {/if}
</div>

<style>
  .connect-card {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 12px;
    border: 1px solid #d6d3f0;
    background: #f7f6ff;
    border-radius: 12px;
  }
  .connect-card.settings {
    padding: 0;
    border: none;
    background: transparent;
    border-radius: 0;
  }
  .connect-title {
    margin: 0 0 4px;
    font-size: 0.95rem;
    font-weight: 650;
    color: #111;
  }
  .connect-lead,
  .connect-detail-lead,
  .connect-footnote {
    margin: 0;
    font-size: 0.82rem;
    line-height: 1.45;
    color: #555;
  }
  .connect-footnote {
    color: #777;
  }
  .connect-detail {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding-top: 2px;
  }
  .url-row {
    display: flex;
    gap: 6px;
    align-items: stretch;
  }
  .url-value {
    flex: 1;
    min-width: 0;
    background: #fff;
    border: 1px solid #ddd6fe;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 0.72rem;
    word-break: break-all;
    color: #222;
  }
  .copy-btn,
  .primary-btn,
  .dismiss-btn {
    font: inherit;
    cursor: pointer;
    border-radius: 8px;
  }
  .copy-btn {
    flex-shrink: 0;
    border: 1px solid #c7c3e8;
    background: #fff;
    color: #333;
    padding: 0 10px;
    font-size: 0.8rem;
  }
  .steps {
    margin: 0;
    padding-left: 1.15rem;
    color: #444;
    font-size: 0.8rem;
    line-height: 1.45;
  }
  .detail-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
  }
  .primary-btn {
    border: none;
    background: #111;
    color: #fff;
    padding: 7px 12px;
    font-size: 0.82rem;
    font-weight: 600;
  }
  .text-btn,
  .dismiss-btn,
  .text-link {
    background: none;
    border: none;
    padding: 0;
    color: #4338ca;
    font-size: 0.8rem;
    text-decoration: underline;
    cursor: pointer;
  }
  .dismiss-btn {
    align-self: flex-start;
    color: #666;
  }
</style>
