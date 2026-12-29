<script>
  import { onMount } from 'svelte';
  import { _ } from 'svelte-i18n';
  import { backend } from '$lib/canisters.js';
  import LegalText from '$lib/components/LegalText.svelte';
  import { dayOf, loadLegalText } from '$lib/legal/legal-text.js';

  /** Which text. It is in English only, whatever the page's language. @type {'terms' | 'privacy'} */
  export let doc;

  /** @type {import('$lib/legal/legal-text.js').LegalText | null} null until the registry has answered */
  let shown = null;
  $: title = shown?.blocks[0]?.text ?? $_(`footer.${doc}`);

  onMount(async () => {
    shown = await loadLegalText((args) => backend.get_legal_text(args), doc);
  });
</script>

<svelte:head>
  <title>{title} | {$_('page_title')}</title>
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
      <h1>{title}</h1>
      {#if shown === null}
        <p class="meta">Loading…</p>
      {:else if shown.failed}
        <p class="notice" role="alert">This text could not be loaded. Please reload the page.</p>
      {:else if !shown.blocks.length}
        <p class="notice" role="status">This text has not been published here yet.</p>
      {:else}
        <LegalText blocks={shown.blocks} />
        <p class="meta">Last changed on {dayOf(shown.changes.at(-1).set_at)}.</p>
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
