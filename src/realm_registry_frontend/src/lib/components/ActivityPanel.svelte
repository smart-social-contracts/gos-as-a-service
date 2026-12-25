<script>
  /**
   * The Activity panel: what changed in the realms, from the registry's feed (`list_activity`), grouped by day.
   * Opened by the button beside the top-left menu button; an entry whose realm the directory shows opens it.
   * Each line starts with the realm's logo (its letter when it has none or is gone), a globe for the network's day
   * line, a crossed-out eye for unlisted realms, which the feed never names, or the GOS mark for a release; realm
   * names are in bold.
   */
  import { createEventDispatcher } from 'svelte';
  import { _, locale } from 'svelte-i18n';
  import { httpsHref } from '$lib/https-href.js';
  import {
    addPage,
    dayLabel,
    describeCounts,
    entryIcon,
    entryParts,
    entryRealm,
    entryTime,
    fetchActivityPage,
    groupByDay,
    opensRealm,
  } from '$lib/activity.js';
  import { HOST_SPLASH_MARK_PATH } from '$lib/realm-utils.js';
  import RealmLogo from './RealmLogo.svelte';
  import UnlistedIcon from './UnlistedIcon.svelte';

  export let open = false;
  /** The registry backend actor; the panel reads nothing until it is set and the panel is open. */
  export let backend = null;
  /** The realms the directory shows now: their entries show their logo and open them. */
  export let realms = [];

  const dispatch = createEventDispatcher();

  let entries = [];
  let next = null;
  let loading = false;
  let failed = false;
  let now = Date.now();

  // Read the newest page each time the panel opens: the feed is a cheap query and changes every minute.
  $: if (open && backend) loadNewest();

  $: groups = groupByDay(entries, now);
  $: realmsById = new Map(realms.map((realm) => [realm.id, realm]));

  async function loadNewest() {
    await load(0, true);
  }

  async function loadOlder() {
    await load(next, false);
  }

  async function load(fromId, fresh) {
    if (loading) return;
    loading = true;
    failed = false;
    try {
      const page = await fetchActivityPage(backend, fromId);
      entries = fresh ? page.entries : addPage(entries, page.entries);
      next = page.next;
      now = Date.now();
    } catch (err) {
      console.warn('Activity failed:', err?.message || err);
      failed = true;
    } finally {
      loading = false;
    }
  }

  function choose(entry) {
    if (opensRealm(entry, realmsById)) dispatch('select', { realmId: entry.realm_id });
  }

  function onKeydown(e) {
    if (open && e.key === 'Escape') dispatch('close');
  }
</script>

<svelte:window on:keydown={onKeydown} />

{#if open}
  <aside class="activity-panel" aria-label={$_('activity.title')} data-activity-panel>
    <header class="activity-head">
      <h2>{$_('activity.title')}</h2>
      <button type="button" class="activity-close" on:click={() => dispatch('close')} aria-label={$_('activity.close')}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
          <line x1="6" y1="6" x2="18" y2="18"></line>
          <line x1="18" y1="6" x2="6" y2="18"></line>
        </svg>
      </button>
    </header>

    <div class="activity-body">
      {#each groups as group (group.day.getTime())}
        <section class="activity-day">
          <h3>{dayLabel(group, $_, $locale)}</h3>
          {#if group.network}
            <p class="activity-network">
              <span class="activity-lead">
                <svg class="activity-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" aria-hidden="true">
                  <circle cx="12" cy="12" r="9"></circle>
                  <line x1="3" y1="12" x2="21" y2="12"></line>
                  <path d="M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18z"></path>
                </svg>
              </span>
              <span>{$_('activity.network', { values: { counts: describeCounts(group.network, $_) } })}</span>
            </p>
          {/if}
          {#if group.unlisted}
            <p class="activity-network" data-activity-unlisted>
              <span class="activity-lead"><UnlistedIcon /></span>
              <span>{$_('activity.unlisted', { values: { counts: describeCounts(group.unlisted, $_) } })}</span>
            </p>
          {/if}
          <ul>
            {#each group.entries as entry (entry.id)}
              <li>
                {#if opensRealm(entry, realmsById)}
                  <button type="button" class="activity-entry" on:click={() => choose(entry)}>
                    <span class="activity-lead"><RealmLogo realm={entryRealm(entry, realmsById)} small /></span>
                    <span class="activity-text">{#each entryParts(entry, $_) as part}{#if part.name}<strong>{part.text}</strong>{:else}{part.text}{/if}{/each}</span>
                    <time datetime={new Date(entry.at * 1000).toISOString()}>{entryTime(entry, group, $_, $locale, now)}</time>
                  </button>
                {:else}
                  <div class="activity-entry">
                    <span class="activity-lead">
                      {#if entryIcon(entry) === 'gos'}
                        <img class="activity-icon activity-mark" src={HOST_SPLASH_MARK_PATH} alt="" />
                      {:else if entryIcon(entry) === 'unlisted'}
                        <UnlistedIcon />
                      {:else}
                        <RealmLogo realm={entryRealm(entry, realmsById)} small />
                      {/if}
                    </span>
                    <span class="activity-text">
                      {#each entryParts(entry, $_) as part}{#if part.name}<strong>{part.text}</strong>{:else}{part.text}{/if}{/each}
                      {#if entry.kind === 'version_released' && httpsHref(entry.values?.notes)}
                        · <a href={httpsHref(entry.values.notes)} target="_blank" rel="noopener noreferrer">{$_('activity.notes')}</a>
                      {/if}
                    </span>
                    {#if entryTime(entry, group, $_, $locale, now)}
                      <time datetime={new Date(entry.at * 1000).toISOString()}>{entryTime(entry, group, $_, $locale, now)}</time>
                    {/if}
                  </div>
                {/if}
              </li>
            {/each}
          </ul>
        </section>
      {/each}

      {#if failed}
        <p class="activity-note">
          {$_('activity.error')}
          <button type="button" class="activity-more" on:click={entries.length ? loadOlder : loadNewest}>{$_('activity.retry')}</button>
        </p>
      {:else if loading}
        <p class="activity-note" aria-busy="true">{$_('activity.loading')}</p>
      {:else if !entries.length}
        <p class="activity-note">{$_('activity.empty')}</p>
      {/if}

      {#if next !== null && !loading && !failed}
        <button type="button" class="activity-more" on:click={loadOlder}>{$_('activity.older')}</button>
      {/if}
    </div>
  </aside>
{/if}

<style>
  /* From under the top-left buttons down to just above the realm figures. */
  .activity-panel {
    position: fixed;
    top: calc(var(--test-mode-banner-height, 0px) + 1rem + 60px + 0.75rem);
    left: 1rem;
    bottom: 5rem;
    z-index: 190;
    width: min(450px, calc(100vw - 2rem));
    display: flex;
    flex-direction: column;
    border-radius: 18px;
    border: 1px solid rgba(255, 255, 255, 0.55);
    background: rgba(255, 255, 255, 0.82);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.08);
    backdrop-filter: blur(18px) saturate(1.2);
    -webkit-backdrop-filter: blur(18px) saturate(1.2);
    color: var(--text-primary);
    font-family: var(--font-family);
    animation: activity-in 0.22s cubic-bezier(0.22, 1, 0.36, 1);
  }

  @keyframes activity-in {
    from {
      opacity: 0;
      transform: translateY(-5px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }

  .activity-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.85rem 0.85rem 0.5rem 1.1rem;
  }

  h2 {
    margin: 0;
    font-size: 1rem;
    font-weight: 600;
  }

  .activity-close {
    display: inline-flex;
    width: 32px;
    height: 32px;
    align-items: center;
    justify-content: center;
    padding: 0;
    border: none;
    border-radius: 50%;
    background: transparent;
    color: var(--text-secondary);
    cursor: pointer;
  }

  .activity-close:hover {
    background: rgba(0, 0, 0, 0.05);
    color: var(--text-primary);
  }

  .activity-close svg {
    width: 18px;
    height: 18px;
  }

  .activity-body {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 0 0.6rem 0.9rem;
  }

  .activity-day h3 {
    margin: 0.75rem 0.5rem 0.35rem;
    font-size: 0.75rem;
    font-weight: 600;
    letter-spacing: 0.02em;
    text-transform: uppercase;
    color: var(--text-tertiary);
  }

  .activity-network {
    display: flex;
    gap: 0.75rem;
    margin: 0;
    padding: 0.2rem 0.5rem 0.4rem;
    font-size: 0.8125rem;
    line-height: 1.35;
    color: var(--text-secondary);
  }

  /* One text line tall, so the logo or icon sits centred on the sentence's first line however far it wraps. */
  .activity-lead {
    flex-shrink: 0;
    display: flex;
    align-self: flex-start;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 1.35em;
  }

  .activity-icon {
    width: 20px;
    height: 20px;
    color: var(--text-tertiary);
    object-fit: contain;
  }

  /* The portal's mark is light gray; drawn in the globe's own --text-tertiary (#737373: black, then 45% inverted). */
  .activity-mark {
    filter: brightness(0) invert(45%);
  }

  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  .activity-entry {
    display: flex;
    box-sizing: border-box;
    width: 100%;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.45rem 0.5rem;
    border: none;
    border-radius: 10px;
    background: transparent;
    color: inherit;
    font: inherit;
    font-size: 0.875rem;
    line-height: 1.35;
    text-align: left;
  }

  button.activity-entry {
    cursor: pointer;
  }

  button.activity-entry:hover,
  button.activity-entry:focus-visible {
    background: rgba(0, 0, 0, 0.05);
  }

  .activity-text {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .activity-text strong {
    font-weight: 600;
  }

  .activity-text a {
    color: var(--text-primary);
  }

  time {
    flex-shrink: 0;
    font-size: 0.75rem;
    color: var(--text-tertiary);
    white-space: nowrap;
  }

  .activity-note {
    margin: 0.75rem 0.5rem;
    font-size: 0.8125rem;
    color: var(--text-secondary);
  }

  .activity-more {
    margin: 0.5rem;
    padding: 0.35rem 0.8rem;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--surface);
    color: var(--text-primary);
    font: inherit;
    font-size: 0.8125rem;
    cursor: pointer;
  }

  .activity-more:hover {
    background: var(--surface-2);
  }

  @media (max-width: 900px) {
    .activity-panel {
      top: calc(var(--test-mode-banner-height, 0px) + 1rem + 56px + 0.75rem);
    }
  }

  /* Phones: the width of the screen less 16 px a side, above the realm figures and links of the bottom chrome
     (about 4.75rem tall: the figures, the stages, the links, the version). */
  @media (max-width: 767px) {
    .activity-panel {
      left: 16px;
      width: calc(100vw - 32px);
      bottom: calc(5.5rem + env(safe-area-inset-bottom, 0px));
    }
  }

  @media (max-width: 480px) {
    .activity-panel {
      top: calc(var(--test-mode-banner-height, 0px) + 0.75rem + 44px + 0.6rem);
    }
  }
</style>
