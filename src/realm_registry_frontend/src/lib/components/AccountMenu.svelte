<script>
  /** The account's picture and its menu: the account ID, My Dashboard, and `login` or `logout`, which the page handles. */
  import { createEventDispatcher } from 'svelte';
  import { _ } from 'svelte-i18n';
  import { authSession } from '$lib/stores/authSession.js';

  const dispatch = createEventDispatcher();

  let root;
  let showAuthMenu = false;
  let avatarFailed = false;
  let copyLabel = 'copy_principal';

  $: principalText = $authSession.principal?.toText?.() || '';
  $: avatarUrl = principalText
    ? `https://api.dicebear.com/9.x/glass/svg?seed=${encodeURIComponent(principalText)}`
    : '';
  $: if (principalText) avatarFailed = false;

  function choose(action) {
    showAuthMenu = false;
    dispatch(action);
  }

  async function copyPrincipal() {
    try {
      await navigator.clipboard.writeText(principalText);
      copyLabel = 'copied';
    } catch {
      copyLabel = 'copy_failed';
    }
    setTimeout(() => (copyLabel = 'copy_principal'), 2000);
  }

  function closeOutside({ target }) {
    if (!root?.contains(target)) showAuthMenu = false;
  }

  function closeLeft({ relatedTarget }) {
    if (relatedTarget) closeOutside({ target: relatedTarget });
  }

  function closeOnEscape(event) {
    if (event.key !== 'Escape' || !showAuthMenu) return;
    event.preventDefault();
    showAuthMenu = false;
    root.querySelector('.auth-btn')?.focus();
  }
</script>

<svelte:window on:click|capture={closeOutside} on:keydown={closeOnEscape} />

<div class="auth-item" bind:this={root} on:focusout={closeLeft}>
  <button
    type="button"
    class="corner-btn auth-btn"
    class:auth-btn-avatar={principalText}
    class:active={showAuthMenu}
    on:click={() => (showAuthMenu = !showAuthMenu)}
    title={principalText || $_('auth.login')}
    aria-label={principalText ? $_('auth.account') : $_('auth.login')}
    aria-expanded={showAuthMenu}
  >
    {#if avatarUrl && !avatarFailed}
      <img src={avatarUrl} alt="" class="auth-avatar" width="40" height="40" on:error={() => (avatarFailed = true)} />
    {:else}
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
        <circle cx="12" cy="7" r="4"></circle>
      </svg>
    {/if}
  </button>

  <div class="auth-menu" hidden={!showAuthMenu}>
    {#if principalText}
      <div class="menu-account">
        <span class="menu-meta">{$_('auth.signed_in')}</span>
        <button type="button" class="copy-btn" aria-live="polite" on:click={copyPrincipal}>{$_(`dashboard.${copyLabel}`)}</button>
        <span class="principal-text">{principalText}</span>
      </div>
      <a href="/my-dashboard" class="menu-option" on:click={() => (showAuthMenu = false)}>{$_('dashboard.title')}</a>
      <button type="button" class="menu-option menu-option-danger" on:click={() => choose('logout')}>{$_('auth.logout')}</button>
    {:else}
      <button type="button" class="menu-option menu-option-primary" on:click={() => choose('login')}>{$_('auth.sign_in_ii')}</button>
    {/if}
  </div>
</div>

<style>
  .auth-item {
    position: relative;
  }

  .auth-item .auth-btn.auth-btn-avatar,
  .auth-item .auth-btn.auth-btn-avatar:hover,
  .auth-item .auth-btn.auth-btn-avatar.active {
    background: transparent;
    border: none;
    box-shadow: none;
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
  }

  .auth-item .auth-btn.auth-btn-avatar:hover,
  .auth-item .auth-btn.auth-btn-avatar.active {
    transform: scale(1.05);
  }

  .auth-avatar {
    display: block;
    width: 40px;
    height: 40px;
    max-width: none;
    max-height: none;
    border-radius: 50%;
    object-fit: cover;
    pointer-events: none;
  }

  .auth-menu {
    position: absolute;
    top: calc(100% + 0.5rem);
    right: 0;
    z-index: 230;
    box-sizing: border-box;
    width: min(18rem, calc(100vw - 2rem));
    padding: 0.4rem;
    background: var(--account-menu-bg, rgba(255, 255, 255, 0.36));
    border: 1px solid var(--account-menu-border, rgba(255, 255, 255, 0.42));
    border-radius: 14px;
    box-shadow: 0 14px 36px rgba(0, 0, 0, 0.1);
    backdrop-filter: blur(20px) saturate(1.35);
    animation: menu-in 0.18s ease-out;
  }

  @keyframes menu-in {
    from {
      opacity: 0;
      transform: translateY(-4px);
    }
  }

  .menu-account {
    display: grid;
    grid-template-columns: 1fr auto;
    align-items: center;
    gap: 0.35rem 0.5rem;
    margin-bottom: 0.3rem;
    padding: 0.5rem 0.65rem 0.65rem;
    border-bottom: 1px solid rgba(23, 23, 23, 0.1);
    color: rgba(38, 38, 38, 0.75);
    font-size: 0.75rem;
  }

  .principal-text {
    grid-column: 1 / -1;
    font-family: ui-monospace, monospace;
    font-size: 0.6875rem;
    line-height: 1.5;
    word-break: break-all;
  }

  .copy-btn {
    padding: 0.125rem 0.5rem;
    border: 1px solid rgba(23, 23, 23, 0.15);
    border-radius: 0.375rem;
    background: rgba(255, 255, 255, 0.6);
    color: #404040;
    font: inherit;
    cursor: pointer;
  }

  .menu-option {
    display: block;
    box-sizing: border-box;
    width: 100%;
    padding: 0.55rem 0.65rem;
    border: none;
    border-radius: 10px;
    background: transparent;
    text-align: left;
    font-size: 0.8125rem;
    font-family: inherit;
    color: #171717;
    text-decoration: none;
    cursor: pointer;
    transition: background 0.15s ease;
  }

  .copy-btn:hover,
  .menu-option:hover {
    background: rgba(23, 23, 23, 0.06);
  }

  .menu-option-primary {
    font-weight: 600;
  }

  .menu-option-danger {
    color: #b91c1c;
  }
</style>
