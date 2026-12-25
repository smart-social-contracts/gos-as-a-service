<script>
  import { browser } from '$app/environment';
  import { _, locale } from 'svelte-i18n';
  import { hideForSession, readHiddenForSession } from '$lib/bar-session.js';
  import { BAR_LINKS, barMessage } from '$lib/environment-bar.js';
  import { registryRuntimeFlags } from '$lib/stores/registryRuntimeFlags.js';
  import { topBannerInset } from '$lib/top-banner-inset.js';

  /** Which bar ($lib/environment-bar.js). @type {import('$lib/environment-bar.js').Bar} */
  export let bar;

  // On every page, an embedded realm's (/r/…) included: the realm then shows no bar of its own. Hide lasts until the
  // tab is closed.
  const session = () => sessionStorage;
  let hidden = browser && readHiddenForSession(session);

  $: label = $_(`environment_bar.${bar}.label`);
  $: own = $_(`environment_bar.${bar}.message`);
  // Nobody can word away that the site is not set up.
  $: message = bar === 'unknown' ? own : barMessage($registryRuntimeFlags.barMessages, $locale, own);

  function hide() {
    hidden = true;
    if (browser) hideForSession(session);
  }

  const external = (href) => href.startsWith('https:');
</script>

{#if !hidden}
  <div class="environment-bar" data-bar={bar} use:topBannerInset role="region" aria-label={label}>
    <p>
      <strong>{label}</strong> · {message}&ensp;
      {#each BAR_LINKS[bar] as link (link.href)}
        {' '}<a href={link.href} target={external(link.href) ? '_blank' : undefined} rel="noopener noreferrer">{$_(link.text)}</a>
      {/each}
    </p>
    <button type="button" on:click={hide} title={$_('environment_bar.hide_hint')}>{$_('environment_bar.hide')}</button>
  </div>
{/if}

<style>
  .environment-bar {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    z-index: 400;
    display: flex;
    align-items: center;
    gap: 0.75rem;
    background: #f3f4f6;
    color: #374151;
    border-bottom: 1px solid #d1d5db;
    padding: 0.25rem 1rem;
    font-size: 0.8125rem;
    line-height: 1.4;
    font-family: var(--font-family);
  }
  p { margin: 0; flex: 1; min-width: 0; }
  strong { color: #111827; }
  a { color: inherit; text-decoration: underline; margin-right: 0.5rem; white-space: nowrap; }
  button {
    flex-shrink: 0;
    border: 1px solid #d1d5db;
    background: #fff;
    color: inherit;
    border-radius: 0.375rem;
    padding: 0.0625rem 0.5rem;
    font-size: 0.75rem;
    font-weight: 500;
    cursor: pointer;
  }
  button:hover { background: #e5e7eb; }
</style>
