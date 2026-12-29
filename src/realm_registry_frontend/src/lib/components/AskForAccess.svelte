<!-- What a user sees who is not on the AI server's whitelist, which is on during the alpha: how to ask for access. -->
<script>
  import { _ } from 'svelte-i18n';
  import { LEGAL_CONTACT_EMAIL } from '$lib/legal/legal-info.js';

  /** The user's IC principal as text. */
  export let principal;

  $: mail = `mailto:${LEGAL_CONTACT_EMAIL}?subject=${encodeURIComponent($_('aiAccess.subject'))}&body=${encodeURIComponent(
    `${$_('aiAccess.body')}\r\n\r\n${principal}`,
  )}`;
</script>

<div class="ask-for-access">
  <h4>{$_('aiAccess.title')}</h4>
  <p>{$_('aiAccess.text')}</p>
  <a class="ask-btn" href={mail}>{$_('aiAccess.button')}</a>
  <dl>
    <dt>{$_('aiAccess.email')}</dt>
    <dd>{LEGAL_CONTACT_EMAIL}</dd>
    <dt>{$_('aiAccess.user_id')}</dt>
    <dd>{principal}</dd>
  </dl>
</div>

<style>
  .ask-for-access {
    border: 1px solid #ddd6fe;
    background: #f5f4ff;
    border-radius: 1rem;
    padding: 1.5rem;
    color: #171717;
    font-size: 0.875rem;
    line-height: 1.5;
  }
  h4 {
    font-size: 1rem;
    font-weight: 600;
    margin: 0 0 0.5rem;
  }
  p {
    margin: 0 0 1rem;
  }
  .ask-btn {
    display: inline-block;
    padding: 0.6rem 1.5rem;
    background: #171717;
    color: #fff;
    border-radius: 0.5rem;
    font-weight: 600;
    text-decoration: none;
  }
  .ask-btn:hover {
    background: #404040;
  }
  dl {
    margin: 1rem 0 0;
    font-size: 0.82rem;
  }
  dt {
    color: #525252;
  }
  dd {
    margin: 0 0 0.5rem;
    word-break: break-all;
    user-select: all;
  }
</style>
