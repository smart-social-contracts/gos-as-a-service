<script>
  import { _ } from 'svelte-i18n';
  import LegalText from '$lib/components/LegalText.svelte';
  import { readSignInText, signInScreen, signInText } from '$lib/legal/signin-screen.js';

  let accepted = false;
  /** @type {HTMLElement | null} */
  let dialog = null;

  $: blocks = $signInText?.blocks ?? [];
  $: ready = $signInText !== null && !$signInText.failed;
  $: words = (kind) => blocks.find((block) => block.kind === kind)?.text;
  $: if (!$signInScreen) accepted = false;
  $: dialog?.focus();
</script>

<svelte:window on:keydown={(event) => event.key === 'Escape' && $signInScreen?.cancel()} />

{#if $signInScreen}
  <div class="overlay">
    <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="signin-screen-title" tabindex="-1" bind:this={dialog}>
      <h1 id="signin-screen-title">{words('title') ?? $_('signin_screen.title')}</h1>
      <div class="body" lang={blocks.length ? 'en' : undefined}>
        {#if $signInText === null}
          <p role="status">{$_('signin_screen.loading')}</p>
        {:else if $signInText.failed}
          <p role="alert">{$_('signin_screen.failed')}</p>
        {:else}
          <LegalText {blocks} bind:accepted />
        {/if}
      </div>
      <div class="actions">
        <button type="button" class="cancel" on:click={$signInScreen.cancel}>{$_('signin_screen.cancel')}</button>
        {#if $signInText?.failed}
          <button type="button" class="go" on:click={() => readSignInText()}>{$_('signin_screen.retry')}</button>
        {:else}
          <button type="button" class="go" disabled={!ready || (blocks.length > 0 && !accepted)} on:click={$signInScreen.accept}>
            {words('button') ?? $_('signin_screen.continue')}
          </button>
        {/if}
      </div>
    </div>
  </div>
{/if}

<style>
  .overlay {
    position: fixed;
    inset: 0;
    z-index: 3000;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 1rem;
    background: rgba(0, 0, 0, 0.45);
  }

  .dialog {
    display: flex;
    flex-direction: column;
    box-sizing: border-box;
    width: 100%;
    max-width: 34rem;
    max-height: calc(100dvh - 2rem);
    background: #fff;
    border-radius: 0.875rem;
    padding: 1.5rem;
    color: #525252;
    font-family: var(--font-family);
    outline: none;
  }

  h1 {
    margin: 0 0 0.75rem;
    font-size: 1.375rem;
    font-weight: 700;
    color: #171717;
  }

  .body {
    overflow-y: auto;
  }

  .actions {
    display: flex;
    justify-content: flex-end;
    gap: 0.5rem;
    padding-top: 1rem;
  }

  button {
    padding: 0.625rem 1.125rem;
    border: 1px solid #d4d4d4;
    border-radius: 0.5rem;
    font: inherit;
    font-size: 0.9375rem;
    font-weight: 600;
    background: #fff;
    color: #171717;
    cursor: pointer;
  }

  .go {
    background: #171717;
    border-color: #171717;
    color: #fff;
  }

  .go:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
</style>
