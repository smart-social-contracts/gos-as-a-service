<script>
  import { browser } from '$app/environment';
  import { _, locale } from 'svelte-i18n';
  import { hideForSession, readHiddenForSession } from '$lib/bar-session.js';
  import { BAR_LINKS, alphaMessage } from '$lib/environment-bars.js';
  import { registryRuntimeFlags } from '$lib/stores/registryRuntimeFlags.js';
  import { topBannerInset } from '$lib/top-banner-inset.js';

  /** Which bars, from the top ($lib/environment-bars.js). @type {import('$lib/environment-bars.js').Bar[]} */
  export let bars;

  // On every page, an embedded realm's (/r/…) included: the realm then shows no bar of its own. Each bar has its own
  // Hide, which lasts until the tab is closed.
  const session = () => sessionStorage;
  let shown = bars.filter((bar) => !(browser && readHiddenForSession(session, bar)));

  // Only the Alpha message can be changed: nobody can word away that a site is staging, the demo or not set up.
  $: message = (bar) => {
    const own = $_(`environment_bar.${bar}.message`);
    return bar === 'alpha' ? alphaMessage($registryRuntimeFlags.alphaMessages, $locale, own) : own;
  };

  function hide(bar) {
    shown = shown.filter((other) => other !== bar);
    if (browser) hideForSession(session, bar);
  }

  const external = (href) => href.startsWith('https:');
</script>

{#if shown.length}
  <div class="environment-bars" use:topBannerInset>
    {#each shown as bar (bar)}
      <div class="environment-bar" data-bar={bar} role="region" aria-label={$_(`environment_bar.${bar}.label`)}>
        <p>
          <strong>{$_(`environment_bar.${bar}.label`)}</strong> {bar === 'alpha' ? '-' : '·'}
          {#if bar === 'staging' || bar === 'demo'}<strong>{$_('environment_bar.caution')}</strong>{/if}
          {message(bar)}&ensp;
          {#each BAR_LINKS[bar] as link (link.href)}
            {' '}<a href={link.href} target={external(link.href) ? '_blank' : undefined} rel="noopener noreferrer">{$_(link.text)}</a>
          {/each}
        </p>
        <button type="button" on:click={() => hide(bar)} title={$_('environment_bar.hide_hint')}>{$_('environment_bar.hide')}</button>
      </div>
    {/each}
  </div>
{/if}

<style>
  .environment-bars {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    z-index: 400;
  }
  .environment-bar {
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
  @media (min-width: 1024px) {
    .environment-bars { display: flex; }
    .environment-bar { flex: 1; }
  }
</style>
