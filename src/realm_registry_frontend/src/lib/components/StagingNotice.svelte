<script>
  import { browser } from '$app/environment';
  import { _ } from 'svelte-i18n';
  import { topBannerInset } from '$lib/top-banner-inset.js';
  import { hideForSession, readHiddenForSession } from '$lib/demo-banner-session.js';

  // The staging portal's notice: one line, on every page including an embedded realm's (/r/…), which then shows no
  // demo banner of its own. Hide works like the demo banner's: until the tab is closed.
  // `unknown`: the same bar for a portal whose environment is missing or misspelled ($lib/demo-environment.js).
  export let unknown = false;
  const KEY = unknown ? 'unknown_environment_hidden' : 'staging_notice_hidden';
  $: text = $_(unknown ? 'staging_notice.unknown' : 'staging_notice.text');
  const session = () => sessionStorage;

  let hidden = browser && readHiddenForSession(session, KEY);

  function hide() {
    hidden = true;
    if (browser) hideForSession(session, KEY);
  }
</script>

{#if !hidden}
  <div class="staging-notice" use:topBannerInset role="region" aria-label={text}>
    <p class="text">{text}</p>
    <button type="button" class="hide" on:click={hide} title={$_('staging_notice.hide_hint')}>
      {$_('staging_notice.hide')}
    </button>
  </div>
{/if}

<style>
  .staging-notice {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    z-index: 400;
    display: flex;
    align-items: center;
    gap: 0.5rem;
    background: #f3f4f6;
    color: #374151;
    border-bottom: 1px solid #d1d5db;
    padding: 0.25rem 1rem;
    font-size: 0.8125rem;
    line-height: 1.35;
    font-family: var(--font-family);
  }
  .text {
    margin: 0;
    flex: 1;
    min-width: 0;
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .hide {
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
  .hide:hover { background: #e5e7eb; }
</style>
