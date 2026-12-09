<script>
  /**
   * A realm's logo, or the first letter of its name in a gray square when it has none (or the logo fails to load).
   * The realm cards show it at 36 px; the Activity panel `small`, with the logo round.
   */
  import { acceptedRealmImageUrl, realmInitial, resolvedRealmLogoUrl } from '$lib/realm-utils.js';

  export let realm;
  export let small = false;

  let src = '';
  let failed = false;
  let checked;

  $: name = realm?.name || realm?.realm_name || '';
  $: check(resolvedRealmLogoUrl(realm || {}));

  // Only a real image that is not a template leftover is shown; each URL is checked once per page.
  async function check(url) {
    if (url === checked) return;
    checked = url;
    failed = false;
    src = '';
    const accepted = await acceptedRealmImageUrl(url);
    if (url === checked) src = accepted;
  }
</script>

<span class="realm-logo-container" class:small>
  {#if src && !failed}
    <img {src} alt="" class="realm-logo" on:error={() => (failed = true)} />
  {:else}
    <span class="realm-logo-fallback">{realmInitial(name)}</span>
  {/if}
</span>

<style>
  .realm-logo-container {
    flex-shrink: 0;
    display: flex;
  }

  .realm-logo,
  .realm-logo-fallback {
    width: 36px;
    height: 36px;
    border-radius: 8px;
    border: 1px solid var(--border);
  }

  .realm-logo {
    object-fit: contain;
    background: var(--surface);
  }

  .realm-logo-fallback {
    background: var(--surface-2);
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 600;
    color: var(--text-secondary);
    font-size: 1rem;
  }

  .small .realm-logo,
  .small .realm-logo-fallback {
    width: 22px;
    height: 22px;
    border-radius: 5px;
  }

  .small .realm-logo {
    border-radius: 50%;
  }

  .small .realm-logo-fallback {
    font-size: 0.6875rem;
  }
</style>
