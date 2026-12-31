<script>
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  import { _ } from 'svelte-i18n';
  import { syncAuthSession } from '$lib/stores/authSession.js';
  import AccountMenu from './AccountMenu.svelte';

  /** The bar on top of the member's own pages: the way back to the globe, and the account's menu. */
  export let onLogin = () => {};
  export let onLogout = async () => {
    const { logout } = await import('$lib/auth.js');
    await logout();
    await goto('/');
  };

  // The session may have ended in another tab since the layout read it.
  onMount(() => void syncAuthSession().catch(console.error));
</script>

<header class="site-header">
  <a href="/" class="site-home-link" title={$_('dashboard.back_to_realms')}>
    <img src="/images/logo.png" alt="" width="28" height="28" />
    Realms
  </a>
  <AccountMenu on:login={onLogin} on:logout={onLogout} />
</header>

<style>
  .site-header {
    --account-menu-bg: var(--surface);
    --account-menu-border: var(--border);
    position: relative;
    z-index: 100;
    display: flex;
    align-items: center;
    justify-content: space-between;
    box-sizing: border-box;
    height: var(--header-height);
    padding: 0 1.5rem;
    border-bottom: 1px solid var(--border);
    background: var(--surface);
  }

  .site-home-link {
    display: inline-flex;
    align-items: center;
    gap: 0.625rem;
    color: var(--text-primary);
    font-size: 1rem;
    font-weight: 600;
    text-decoration: none;
  }

  .site-home-link:hover {
    color: var(--text-secondary);
  }

  .site-home-link img {
    margin: 0;
  }

  .site-header :global(.corner-btn) {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 40px;
    height: 40px;
    padding: 0;
    border: 1px solid var(--border);
    border-radius: 50%;
    background: var(--surface);
    color: var(--text-primary);
    cursor: pointer;
  }

  .site-header :global(.auth-avatar) {
    width: 36px;
    height: 36px;
  }

  .site-header :global(.corner-btn svg) {
    width: 20px;
    height: 20px;
  }

  @media (max-width: 768px) {
    .site-header {
      padding: 0 1rem;
    }
  }
</style>
