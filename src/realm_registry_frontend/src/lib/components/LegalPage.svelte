<script>
  import { _ } from 'svelte-i18n';
  import { browser } from '$app/environment';
  import { page } from '$app/stores';
  import { backend } from '$lib/canisters.js';
  import { LEGAL_LAST_UPDATED } from '$lib/legal/legal-info.js';
  import { dayOf, loadLegalText } from '$lib/legal/legal-text.js';

  /** Which text. @type {'terms' | 'privacy'} */
  export let doc;
  /** The portal's own text, shown until a registry controller sets another (lib/legal/legal-text.js). Legal texts are in
   *  English only, whatever the page's language: only the way back is translated. */
  export let own;

  /** @type {Awaited<ReturnType<typeof loadLegalText>> | null} null until the registry has answered */
  let shown = null;
  $: text = shown?.text ?? own;
  $: latest = shown?.versions.length ?? 0;
  $: earlier = shown !== null && shown.version < latest;

  // Again at each address: a link from ?version=1 to the current text stays on this page.
  $: if (browser) load($page.url);

  async function load(url) {
    shown = null;
    const loaded = await loadLegalText((args) => backend.get_legal_text(args), doc, own, url.searchParams.get('version'));
    if (url.href === $page.url.href) shown = loaded;
  }
</script>

<svelte:head>
  <title>{text.title} | {$_('page_title')}</title>
</svelte:head>

<div class="legal-page">
  <div class="legal-container">
    <a href="/" class="back-link">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
        <path d="M19 12H5M12 19l-7-7 7-7"/>
      </svg>
      {$_('about.back')}
    </a>
    <article lang="en" aria-busy={shown === null}>
      <h1>{text.title}</h1>
      {#if shown === null}
        <p class="meta">Loading the current text…</p>
      {:else}
        {#if shown.failed}
          <p class="notice" role="alert">
            The current text could not be loaded. A newer one than this may apply: please reload the page.
          </p>
        {:else if earlier}
          <p class="notice" role="status">
            This is an earlier version, replaced on {dayOf(shown.versions[shown.version])}.
            <a href={$page.url.pathname}>Read the current one</a>.
          </p>
        {:else if shown.missing}
          <p class="notice" role="status">The version you asked for could not be shown. This is the current text.</p>
        {/if}
        <p class="meta">Last updated: {text.lastUpdated ?? LEGAL_LAST_UPDATED}</p>
        {#if text.alphaNotice}<p class="notice">{text.alphaNotice}</p>{/if}
        {#each text.sections as section}
          {#if section.heading}<h2>{section.heading}</h2>{/if}
          {#each section.paragraphs as paragraph}
            <p>{paragraph}</p>
          {/each}
        {/each}
        {#if latest}
          <p class="meta">
            All versions:
            {#each shown.versions as setAt, i}{i ? ', ' : ''}<a href="?version={i + 1}">{i + 1} ({dayOf(setAt)})</a>{/each}
          </p>
        {/if}
      {/if}
    </article>
  </div>
</div>

<style>
  .legal-page {
    min-height: 100vh;
    background: #fafafa;
    padding: 2rem;
    font-family: var(--font-family);
  }

  .legal-container {
    max-width: 40rem;
    margin: 0 auto;
    color: #525252;
    line-height: 1.6;
  }

  .back-link {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    color: #525252;
    text-decoration: none;
    font-size: 0.875rem;
    margin-bottom: 1.25rem;
  }

  .back-link:hover {
    color: #171717;
  }

  h1 {
    margin: 0 0 0.5rem;
    font-size: 2rem;
    font-weight: 700;
    color: #171717;
  }

  h2 {
    margin: 1.5rem 0 0.5rem;
    font-size: 1.1rem;
    font-weight: 600;
    color: #171717;
  }

  p {
    margin: 0 0 0.75rem;
    font-size: 0.95rem;
  }

  .meta {
    font-size: 0.85rem;
    color: #737373;
  }

  .notice {
    padding: 0.75rem 1rem;
    border-left: 3px solid #d97706;
    background: rgba(217, 119, 6, 0.08);
  }

  @media (max-width: 768px) {
    .legal-page {
      padding: 1rem;
    }

    h1 {
      font-size: 1.5rem;
    }
  }
</style>
