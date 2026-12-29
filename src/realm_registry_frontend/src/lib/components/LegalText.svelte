<script>
  /** The registry's text, but its title and its button (lib/legal/legal-text.js). @type {import('$lib/legal/legal-text.js').Block[]} */
  export let blocks;
  /** Whether the box of the text is ticked. */
  export let accepted = false;
</script>

{#each blocks as block}
  {#if block.kind === 'heading'}
    <h2>{block.text}</h2>
  {:else if block.kind === 'text' || block.kind === 'box'}
    <svelte:element this={block.kind === 'box' ? 'label' : 'p'} class={block.kind}>
      {#if block.kind === 'box'}<input type="checkbox" bind:checked={accepted} />{/if}
      <span>
        {#each block.runs as run}{#if run.href}<a href={run.href} target="_blank" rel="noopener noreferrer" class:bold={run.bold}>{run.text}</a>{:else}<span class:bold={run.bold}>{run.text}</span>{/if}{/each}
      </span>
    </svelte:element>
  {/if}
{/each}

<style>
  h2 {
    margin: 1.5rem 0 0.5rem;
    font-size: 1.1rem;
    font-weight: 600;
    color: #171717;
  }

  .text,
  .box {
    margin: 0 0 0.75rem;
    font-size: 0.95rem;
    line-height: 1.6;
  }

  .box {
    display: flex;
    gap: 0.625rem;
    padding: 0.75rem;
    border: 1px solid #d4d4d4;
    border-radius: 0.5rem;
    color: #171717;
    cursor: pointer;
  }

  .box input {
    flex: none;
    width: 1.125rem;
    height: 1.125rem;
    margin: 0.2rem 0 0;
  }

  .bold {
    font-weight: 600;
    color: #171717;
  }
</style>
