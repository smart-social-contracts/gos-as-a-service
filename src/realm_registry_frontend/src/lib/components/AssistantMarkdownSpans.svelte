<script>
  /** The inline pieces of an assistant answer (see assistant-markdown.js): text, code, bold, italics and links. */
  export let spans = [];
</script>

{#each spans as span}{#if span.type === 'strong'}<strong><svelte:self spans={span.spans} /></strong
    >{:else if span.type === 'em'}<em><svelte:self spans={span.spans} /></em
    >{:else if span.type === 'code'}<code class="md-code">{span.text}</code
    >{:else if span.type === 'link'}<a href={span.href} class="md-link" target="_blank" rel="noopener noreferrer"
        ><svelte:self spans={span.spans} /></a
      >{:else}{span.text}{/if}{/each}
