<script>
  /**
   * An assistant answer, drawn from the pieces `parseAssistantMarkdown` reads: every piece is text or an
   * element Svelte builds, so nothing the model writes becomes markup.
   *
   * The answer's bubble collapses white space, so the template keeps no space between pieces of its own.
   */
  import { parseAssistantMarkdown } from '$lib/geister/assistant-markdown.js';
  import AssistantMarkdownSpans from './AssistantMarkdownSpans.svelte';

  export let text = '';

  /** The element and class each kind of line is drawn as; a plain line has none. */
  const LINE_ELEMENTS = {
    h1: ['h1', 'md-h1'],
    h2: ['h2', 'md-h2'],
    h3: ['h3', 'md-h3'],
    li: ['li', 'md-li'],
    'li-num': ['li', 'md-li-num'],
  };

  $: blocks = parseAssistantMarkdown(text);
</script>

{#each blocks as block}{#if block.type === 'break'}<br />{:else if block.type === 'pre'}<pre
      class="md-pre"><code>{block.text}</code></pre
    >{:else if LINE_ELEMENTS[block.type]}<svelte:element
      this={LINE_ELEMENTS[block.type][0]}
      class={LINE_ELEMENTS[block.type][1]}><AssistantMarkdownSpans spans={block.spans} /></svelte:element
    >{:else}<AssistantMarkdownSpans spans={block.spans} />{/if}{/each}
