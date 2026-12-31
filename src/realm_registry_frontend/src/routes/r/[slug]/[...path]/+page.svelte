<script>
  import { onMount, onDestroy } from 'svelte';
  import { fade } from 'svelte/transition';
  import { browser } from '$app/environment';
  import { page } from '$app/stores';
  import { resolveSlug } from '$lib/slug-resolver.js';
  import { realmIframeUrl } from '$lib/federation.js';
  import { attachPortalBridge } from '$lib/portal-bridge-host.js';
  import { portalDocumentFocus } from '$lib/portal-focus.js';
  import { requestAssistantOpen } from '$lib/assistant-open.js';
  import { requestAssistantPrompt } from '$lib/assistant-prompt.js';
  import { authSession } from '$lib/stores/authSession.js';
  import { CONFIG } from '$lib/config.js';
  import { fetchRealmInfo } from '$lib/realm-gos-client.js';
  import { openFramedRealm } from '$lib/realm-frame.js';
  import { fetchDeploymentJobsFromInstaller } from '$lib/installer-queue.js';
  import { isUnknownSlugError, findJobForSlug, unknownSlugView } from '$lib/unknown-slug.js';
  import {
    clearSplashBrandHint,
    firstSplashLogoUrl,
    HOST_SPLASH_MARK_PATH,
    resolveAcceptedSplashLogoUrl,
    splashLogoInputFromPortal,
    writeSplashBrandHint,
  } from '$lib/realm-utils.js';
  import RealmsSphereLoader from '$lib/components/RealmsSphereLoader.svelte';

  export let data = {};

  let iframeEl;
  let loading = true;
  let error = '';
  let slugView = null;
  let realm = null;
  let bridge = null;
  // Bare /r/<slug> always loads the realm root. The realm decides
  // member-dashboard vs public-dashboard vs /join. Deep paths are preserved.
  let rootIframePath = '/';
  let creatingPollTimer = null;
  let iframeLoaded = false;
  let iframeReady = false;
  let iframeReadyFallbackTimer = null;
  let splashLogoUrl = '';
  let splashLogoLocked = false;
  let splashValidateToken = 0;
  // True once the realm's runtime flags (configured logo_url) have been read.
  let splashInputsFinal = false;
  // True once we know whether the realm has a brand; until then the loader hides the host mark.
  let splashBrandSettled = false;
  let splashSettleTimer = null;

  function clearSplashSettleTimer() {
    if (splashSettleTimer) {
      clearTimeout(splashSettleTimer);
      splashSettleTimer = null;
    }
  }

  function resetSplashLogo() {
    splashLogoUrl = '';
    splashLogoLocked = false;
    splashInputsFinal = false;
    splashBrandSettled = false;
    splashValidateToken += 1;
    clearSplashSettleTimer();
    if (browser) {
      splashSettleTimer = setTimeout(() => {
        splashSettleTimer = null;
        splashBrandSettled = true;
      }, 4000);
    }
  }

  function settleSplashBrand() {
    splashBrandSettled = true;
    clearSplashSettleTimer();
  }

  function onSplashRealmLogoLoad() {
    splashLogoLocked = true;
    settleSplashBrand();
  }

  $: splashLogoInputs = splashLogoInputFromPortal({ splashHint: data.splashHint, realm });
  $: splashLogoCandidate = firstSplashLogoUrl(splashLogoInputs);
  $: splashPreloadUrl = splashLogoCandidate;

  function queueSplashLogoValidation(inputs, candidate, inputsFinal) {
    if (!browser || !candidate) {
      if (!splashLogoLocked) splashLogoUrl = '';
      if (inputsFinal) settleSplashBrand();
      return;
    }
    const token = ++splashValidateToken;
    void (async () => {
      const accepted = await resolveAcceptedSplashLogoUrl(inputs);
      if (token !== splashValidateToken) return;
      if (accepted) {
        splashLogoUrl = accepted;
      } else {
        if (!splashLogoLocked) splashLogoUrl = '';
        if (inputsFinal) settleSplashBrand();
      }
    })();
  }

  $: queueSplashLogoValidation(splashLogoInputs, splashLogoCandidate, splashInputsFinal);

  $: slug = $page.params.slug;
  $: subPath = $page.url.pathname.replace(new RegExp(`^/r/${slug}`), '') || '/';

  let unsubAuth = () => {};

  onMount(async () => {
    if (!browser) return;
    // If the portal session is (or becomes) available after the iframe's
    // first silent probe was answered with auth:pending, push the delegation
    // without requiring the user to click anything.
    unsubAuth = authSession.subscribe((s) => {
      if (s?.isLoggedIn) void bridge?.refreshDelegation?.();
    });
    await loadRealm();
  });

  onDestroy(() => {
    unsubAuth();
    stopCreatingPoll();
    clearIframeReadyFallback();
    clearSplashSettleTimer();
    bridge?.dispose?.();
    portalDocumentFocus.set(null);
  });

  function clearIframeReadyFallback() {
    if (iframeReadyFallbackTimer) {
      clearTimeout(iframeReadyFallbackTimer);
      iframeReadyFallbackTimer = null;
    }
  }

  function markIframeReady() {
    if (iframeReady) return;
    iframeReady = true;
    clearIframeReadyFallback();
  }

  function startIframeReadyFallback() {
    clearIframeReadyFallback();
    iframeReadyFallbackTimer = setTimeout(() => {
      iframeReadyFallbackTimer = null;
      markIframeReady();
    }, 10000);
  }

  $: if (browser && slugView?.kind === 'creating') {
    startCreatingPoll();
  } else {
    stopCreatingPoll();
  }

  function stopCreatingPoll() {
    if (creatingPollTimer) {
      clearInterval(creatingPollTimer);
      creatingPollTimer = null;
    }
  }

  function startCreatingPoll() {
    if (creatingPollTimer) return;
    creatingPollTimer = setInterval(() => {
      void pollCreatingSlug();
    }, 5000);
  }

  async function pollCreatingSlug() {
    try {
      await openFramedRealm(slug, {
        resolve: (s) => resolveSlug(s, { force: true }),
        readInfo: fetchRealmInfo,
        show: (data) => {
          slugView = null;
          error = '';
          stopCreatingPoll();
          showRealm(data);
        },
        brand: brandRealm
      });
    } catch (e) {
      if (isUnknownSlugError(e, slug)) {
        let jobs = [];
        try {
          jobs = await fetchDeploymentJobsFromInstaller();
        } catch (_) {
          jobs = [];
        }
        slugView = unknownSlugView(slug, findJobForSlug(jobs, slug));
        error = slugView.title;
        if (slugView.kind !== 'creating') {
          clearSplashBrandHint(slug);
          stopCreatingPoll();
        }
      } else {
        slugView = null;
        error = e instanceof Error ? e.message : String(e);
        stopCreatingPoll();
      }
    }
  }

  /** Put the realm in the frame. The splash stays until it says it is ready, not until `brandRealm`. */
  function showRealm(data) {
    realm = {
      slug: data.slug,
      backendCanisterId: data.backend_canister_id,
      frontendCanisterId: data.frontend_canister_id,
      portalUrl: data.portal_url,
      loaderProfile: data.loader_profile || 'realms-iframe-v1',
      logoUrl: '',
      env: CONFIG.deploy_queue_network
    };
  }

  /** The realm's logo, read from its capital, whenever that answers (realm-frame.js). */
  function brandRealm(data, logoUrl) {
    if (realm?.backendCanisterId !== data.backend_canister_id) return;
    realm = { ...realm, logoUrl };
    splashInputsFinal = true;
    writeSplashBrandHint(data.slug || slug, {
      frontendCanisterId: data.frontend_canister_id,
      configuredLogoUrl: logoUrl,
    });
  }

  async function loadRealm() {
    loading = true;
    error = '';
    slugView = null;
    iframeLoaded = false;
    iframeReady = false;
    resetSplashLogo();
    clearIframeReadyFallback();
    stopCreatingPoll();
    bridge?.dispose?.();
    bridge = null;
    try {
      await openFramedRealm(slug, {
        resolve: resolveSlug,
        readInfo: fetchRealmInfo,
        show: showRealm,
        brand: brandRealm
      });
    } catch (e) {
      if (isUnknownSlugError(e, slug)) {
        let jobs = [];
        try {
          jobs = await fetchDeploymentJobsFromInstaller();
        } catch (_) {
          jobs = [];
        }
        slugView = unknownSlugView(slug, findJobForSlug(jobs, slug));
        error = slugView.title;
        clearSplashBrandHint(slug);
      } else {
        slugView = null;
        error = e instanceof Error ? e.message : String(e);
      }
    } finally {
      loading = false;
    }
  }

  function onIframeLoad() {
    if (!iframeEl || !realm) return;
    // Fires on every iframe navigation, including in-frame reloads — re-arm
    // the overlay so a reloaded realm gets the same no-blank-gap treatment.
    iframeLoaded = true;
    iframeReady = false;
    startIframeReadyFallback();
    bridge?.dispose?.();
    bridge = attachPortalBridge(iframeEl, realm, {
      onFocus: (focus) => {
        portalDocumentFocus.set(focus ?? null);
      },
      onAssistantOpen: () => {
        requestAssistantOpen();
      },
      onAssistantPrompt: (payload) => {
        // The panel opens itself for a question it accepts; the realm also
        // sends assistant:open right after, which older realms send alone.
        // The activation is read here, while the gesture that may have caused
        // this message is still observable: it decides whether the question
        // sends itself or waits in the input (`effectiveAutoSend`).
        requestAssistantPrompt(payload, navigator.userActivation);
      },
      onUiReady: () => {
        markIframeReady();
      }
    });
    // Do not syncPath here. The iframe already loaded `iframeSrc` (including
    // portal=1/slug). A host `/join` sync used to `goto('/join')` inside the
    // frame, strip those params, and reload in a loop.
  }

  $: iframePath = subPath === '/' ? rootIframePath : subPath;

  // The query of the address the visitor arrived at (an invitation link: /r/<slug>/join?quarter=…&invite=…) goes to
  // the realm's iframe on that page only: later navigations inside the realm do not carry it along.
  const arrived = { pathname: $page.url.pathname, search: $page.url.search };
  $: arrivedSearch = $page.url.pathname === arrived.pathname ? arrived.search : '';

  $: iframeSrc =
    realm && browser
      ? realmIframeUrl(realm.frontendCanisterId, realm.slug, iframePath, arrivedSearch)
      : '';
</script>

<svelte:head>
  <title>{slug} — Realms</title>
  <link rel="preload" as="image" href={HOST_SPLASH_MARK_PATH} />
  {#if splashPreloadUrl}
    <link rel="preload" as="image" href={splashPreloadUrl} />
  {/if}
</svelte:head>

<div class="portal-shell">
  {#if error}
    <div class="error-box">
      {#if slugView}
        <p class="error-title">{slugView.title}</p>
        {#if slugView.body}
          <p class="error-body">{slugView.body}</p>
        {/if}
        {#if slugView.href}
          <a href={slugView.href}>Open deployment</a>
        {/if}
        <a href="/">Back to registry</a>
        {#if slugView.kind === 'missing'}
          <a href="/deploy-gos">Launch a new realm</a>
        {/if}
        {#if slugView.kind === 'creating'}
          <p class="error-checking">Checking again…</p>
        {/if}
      {:else}
        <p class="error-generic">{error}</p>
        <a href="/">Back to registry</a>
      {/if}
    </div>
  {:else if realm || loading}
    {#if realm}
      <div class="frame-wrap">
        <iframe
          bind:this={iframeEl}
          title="Realm {slug}"
          src={iframeSrc}
          sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-downloads allow-modals"
          referrerpolicy="no-referrer"
          allow="clipboard-write"
          on:load={onIframeLoad}
          class="realm-frame"
        ></iframe>
      </div>
    {/if}
    {#if loading || (realm && !iframeReady)}
      <div
        class="loading-overlay"
        role="status"
        aria-live="polite"
        transition:fade={{ duration: 300 }}
      >
        <RealmsSphereLoader
          size={128}
          logoUrl={splashLogoUrl}
          pending={!splashBrandSettled}
          on:realmLogoLoad={onSplashRealmLogoLoad}
        />
        <p class="loading-label">{iframeLoaded ? 'Preparing realm…' : 'Loading realm'}</p>
      </div>
    {/if}
  {/if}
</div>

<style>
  :global(html),
  :global(body) {
    margin: 0;
    padding: 0;
    background: #fff;
    /* Overflow stays on .portal-shell — body lock leaks to other routes. */
  }

  /* The realm starts below the portal's fixed top banner (the demo notice), never under it: the banner would cover
     the realm's own header and menu. The height is 0 when no banner shows. */
  .portal-shell {
    position: relative;
    display: flex;
    flex-direction: column;
    box-sizing: border-box;
    width: 100%;
    height: 100vh;
    height: 100dvh;
    padding-top: var(--test-mode-banner-height, 0px);
    overflow: hidden;
    background: #fff;
  }
  .frame-wrap {
    position: relative;
    flex: 1;
    display: flex;
    flex-direction: column;
    width: 100%;
    min-height: 0;
  }
  .realm-frame {
    flex: 1;
    width: 100%;
    height: 100%;
    min-height: calc(100vh - var(--test-mode-banner-height, 0px));
    min-height: calc(100dvh - var(--test-mode-banner-height, 0px));
    border: none;
    display: block;
    background: #fff;
  }
  .loading-overlay {
    position: absolute;
    inset: 0;
    z-index: 20;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 1.5rem;
    background: #fff;
  }
  .loading-label {
    margin: 0;
    font-family: 'Inter', ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    font-size: 1.0625rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    color: #737373;
  }
  .error-box {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 0.75rem;
    padding: 2rem;
    text-align: center;
    background: #fff;
  }
  .error-title {
    margin: 0;
    font-size: 0.9375rem;
    font-weight: 500;
    color: #525252;
  }
  .error-body {
    margin: 0;
    font-size: 0.875rem;
    color: #737373;
  }
  .error-generic {
    margin: 0;
    color: #f87171;
  }
  .error-checking {
    margin: 0.5rem 0 0;
    font-size: 0.8125rem;
    color: #a3a3a3;
  }
  .error-box a {
    font-size: 0.875rem;
    color: #2563eb;
    text-decoration: none;
  }
  .error-box a:hover {
    text-decoration: underline;
  }
</style>
