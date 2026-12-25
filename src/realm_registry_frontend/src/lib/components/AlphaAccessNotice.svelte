<script>
  import { _, locale } from 'svelte-i18n';
  import { alphaNoticeText } from '$lib/alpha-notice.js';
  import { ALPHA_INVITE_REQUEST_URL } from '$lib/invite-request-url.js';
  import { registryRuntimeFlags } from '$lib/stores/registryRuntimeFlags.js';

  // A registry controller may change these three texts without a new portal build ($lib/alpha-notice.js).
  $: words = (field) =>
    alphaNoticeText($registryRuntimeFlags.alphaNotice, field, $locale, $_(`alpha_access.${field}`));
</script>

<aside class="alpha-notice" aria-label={words('title')}>
  <!-- First, what this place is: a stranger sees a globe with dots and no word about either. -->
  <p class="what">{words('what')}</p>
  <h2>{words('title')}</h2>
  <p>{words('body')}</p>
  <div class="actions">
    <a class="request" href={ALPHA_INVITE_REQUEST_URL} target="_blank" rel="noopener noreferrer">
      {$_('alpha_access.request')}
    </a>
    <a class="request quiet" href="/what-is-this/index.html">{$_('hub.what_is_this')}</a>
  </div>
  <p class="privacy">
    {$_('alpha_access.privacy')}
    <a href="/privacy" target="_blank" rel="noopener noreferrer">{$_('alpha_access.privacy_link')}</a>.
  </p>
</aside>

<style>
  .alpha-notice {
    max-width: 28rem;
    padding: 1rem 1.25rem;
    border: 1px solid var(--border);
    border-radius: 0.75rem;
    background: var(--surface);
    color: var(--text-primary);
    text-align: center;
  }

  h2 {
    margin: 0 0 0.35rem;
    font-size: 1.05rem;
  }

  p {
    margin: 0 0 0.75rem;
    font-size: 0.9rem;
    color: var(--text-secondary);
  }

  .request {
    display: inline-block;
    padding: 0.5rem 1rem;
    border: 1px solid var(--border);
    border-radius: 0.5rem;
    color: var(--text-primary);
    font-size: 0.9rem;
    font-weight: 500;
    text-decoration: none;
  }

  .what {
    color: var(--text-primary);
    font-size: 0.95rem;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 0.5rem;
  }

  .request.quiet {
    border-color: transparent;
    text-decoration: underline;
  }

  .request:hover {
    background: var(--surface-2);
  }

  .privacy {
    margin: 0.75rem 0 0;
    font-size: 0.8rem;
  }

  .privacy a {
    color: inherit;
    text-decoration: underline;
  }
</style>
