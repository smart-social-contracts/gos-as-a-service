<script>
  import { onMount } from 'svelte';
  import { browser } from '$app/environment';
  import { goto } from '$app/navigation';
  import { page } from '$app/stores';
  import { _, locale } from 'svelte-i18n';
  import { CONFIG } from '$lib/config.js';
  import DeploymentProgress from '$lib/components/DeploymentProgress.svelte';
  import { deploymentJobUrl } from '$lib/deployment-tracker.js';
  import { ACTIVE_JOB_STATUSES } from '$lib/job-status.js';
  import {
    filterVisibleDrafts,
    findDraftForDeployment,
    draftResumeUrl,
    isFailedDeployment,
    canDestroyRealm,
  } from '$lib/wizard-drafts.js';
  import { DEPLOY_WIZARD_STEP, wizardStepLabel } from '$lib/gos-implementations.js';
  import { stageLabel } from '$lib/realm-stages.js';
  import ConfirmModal from '$lib/components/ConfirmModal.svelte';
  import ConnectAgent from '$lib/components/ConnectAgent.svelte';
  import RequestInvitationButton from '$lib/components/RequestInvitationButton.svelte';
  import { awaitingInvitation, loadInvitationState, normalizeInvitationCode } from '$lib/invitation-state.js';
  import {
    indexCreatedRealmsByBackend,
    preferredVisitUrl,
    registryEntryForDeployment,
    isRealmInSetup,
  } from '$lib/user-created-realms.js';
  import { REALM_FILTERS, filterRealmRows, realmStatus } from '$lib/realm-rows.js';
  import {
    buildDashboardDeploymentCards,
    deploymentToDestroyRecord,
  } from '$lib/realm-destroy-progress.js';
  import {
    dismissDestroyRecord,
    loadDestroyRecords,
    saveDestroyRecord,
  } from '$lib/realm-destroy-records.js';
  import { registryRuntimeFlags } from '$lib/stores/registryRuntimeFlags.js';
  import {
    CARD_PAY_UNAVAILABLE_COPY,
    canStartCardCheckout,
    cardPayButtonLabel,
    isCardBillingDisabled,
  } from '$lib/card-billing-flag.js';

  let userPrincipal = null;
  let loading = true;
  let activeTab = 'realms';

  // The card payment service, or null: then only the buy button is off; the balance and vouchers are the registry's.
  const BILLING_SERVICE_URL = CONFIG.billing_service_url;

  // Read tab from URL parameter (?tab=realms | billing | credits | connect)
  $: if (browser && $page.url.searchParams.get('tab')) {
    const tabParam = $page.url.searchParams.get('tab');
    if (tabParam === 'realms') {
      activeTab = 'realms';
    } else if (tabParam === 'connect') {
      activeTab = 'connect';
    } else if (tabParam === 'billing' || tabParam === 'credits') {
      activeTab = 'billing';
    }
  }
  
  // Billing — registry balance (same source as deploy), read as the signed-in user; null: could not be read
  let balance = 0;
  let spentThisMonth = 0;
  let predictedThisMonth = 0;
  let purchases = [];
  let loadingCredits = true;
  
  // Registry rows keyed by backend canister (merged into deployment cards)
  let createdRealms = [];
  let registryRead = false;

  // Deployments data
  let deployments = [];
  /** Full installer job list (before dedupe) for created-realms resolution. */
  let rawDeploymentJobs = [];
  let loadingDeployments = true;
  let deploymentPollInterval = null;
  let deletingDeploymentId = null;
  let retryingDeploymentId = null;
  let deploymentDeleteError = null;
  let deploymentRetryError = null;
  let deleteConfirmDeployment = null;
  let destroyConfirmDeployment = null;
  /** @type {Record<string, { deployment: object, stageIndex: number, startedAt: number, error?: string, complete?: boolean }>} */
  let activeDestroys = {};
  /** @type {object[]} persisted destroyed-realm cards */
  let destroyRecords = [];
  let dismissingDestroyedId = null;
  let deploymentDestroyError = null;
  /** @type {Record<string, string>} job_id -> lifecycle stage */
  let deploymentRealmStages = {};
  /** Expanded redeploy history panels (canonical job id). */
  let expandedJobHistory = {};

  $: dashboardCards = buildDashboardDeploymentCards(
    deployments,
    destroyRecords,
    activeDestroys,
  );

  $: cardBillingOptions = {
    disableCardBilling: !BILLING_SERVICE_URL || $registryRuntimeFlags.testModeDisableCardBilling,
    network: $registryRuntimeFlags.network || CONFIG.deploy_queue_network,
  };
  $: cardBillingDisabled = isCardBillingDisabled(cardBillingOptions);
  $: cardPayLabel = cardPayButtonLabel({
    ...cardBillingOptions,
    availableLabel: $_('dashboard.topup_button'),
  });

  // Wizard drafts
  let wizardDrafts = [];
  
  // Top-up state
  let topUpAmount = 10;
  let topUpLoading = false;
  let topUpError = null;

  // Invitation state: until a code is redeemed the billing tab asks for it instead of a voucher
  let invitationMode = false;
  // null until the registry has answered, so the voucher box does not flash for a user who needs a code
  let principalActivated = null;
  let activationUnreadable = false;
  let invitationCode = '';
  let invitationLoading = false;
  let invitationError = null;
  let invitationSuccess = null;
  $: pendingInvitation = awaitingInvitation({
    invitationMode,
    signedIn: !!userPrincipal,
    activated: principalActivated,
  });

  // Voucher state
  let voucherCode = '';
  let voucherLoading = false;
  let voucherError = null;
  let voucherSuccess = null;
  let redeemedVouchers = [];

  onMount(async () => {
    if (browser) {
      // Check if user is authenticated
      const { isAuthenticated, getPrincipal, ensureTestAuth } = await import('$lib/auth.js');
      const { getTestModeIIBypass } = await import('$lib/config.js');

      let authenticated = false;
      if (getTestModeIIBypass()) {
        const result = await ensureTestAuth();
        authenticated = !!result.principal;
      } else {
        authenticated = await isAuthenticated();
      }
      
      if (!authenticated) {
        // Redirect to home if not logged in
        goto('/');
        return;
      }
      
      userPrincipal = await getPrincipal();
      destroyRecords = loadDestroyRecords(userPrincipal.toText());
      loading = false;

      await loadDeployments();
      loadWizardDrafts();
      
      loadVouchers();
      loadInvitation(getTestModeIIBypass()).catch((err) => {
        console.error('Failed to load invitation state:', err);
        principalActivated = true;
      });
      await loadCredits();
      
      // Start polling for deployment status updates, unless the page was left while it loaded.
      if (!destroyed) startDeploymentPolling();
    }
  });
  
  import { onDestroy } from 'svelte';
  
  let destroyed = false;
  onDestroy(() => {
    destroyed = true;
    // Clean up polling interval
    if (deploymentPollInterval) {
      clearInterval(deploymentPollInterval);
    }
  });

  async function loadCredits() {
    if (!userPrincipal) return;
    loadingCredits = true;
    try {
      const { fetchUserBillingSummary } = await import('$lib/user-credits.js');
      const summary = await fetchUserBillingSummary(
        userPrincipal.toText(),
        createdRealms.length
      );
      balance = summary ? summary.balance : null;
      spentThisMonth = summary ? summary.spentThisMonth : null;
      predictedThisMonth = summary ? summary.predictedThisMonth : null;
      purchases = [];
    } catch (err) {
      console.error('Failed to load credits:', err);
      balance = null;
      spentThisMonth = null;
      predictedThisMonth = null;
      purchases = [];
    } finally {
      loadingCredits = false;
    }
  }

  async function refreshRegistryEntries({ refreshCredits = true } = {}) {
    if (!userPrincipal) return;
    try {
      const { fetchCreatedRealmsForUser } = await import('$lib/user-created-realms.js');
      const next = await fetchCreatedRealmsForUser(
        userPrincipal.toText(),
        rawDeploymentJobs.length ? rawDeploymentJobs : deployments,
        createdRealms,
      );
      createdRealms = next;
      registryRead = true;
      if (refreshCredits) await loadCredits();
    } catch (err) {
      console.error('Failed to load registry entries:', err);
      // Keep previous createdRealms — avoids list flicker on transient errors.
    }
  }

  async function loadWizardDrafts() {
    if (!userPrincipal) return;
    try {
      const { listWizardDrafts } = await import('$lib/wizard-drafts.js');
      wizardDrafts = await listWizardDrafts();
    } catch (err) {
      console.error('Failed to load wizard drafts:', err);
      wizardDrafts = [];
    }
  }

  async function deleteDraft(draftId) {
    try {
      const { deleteWizardDraft } = await import('$lib/wizard-drafts.js');
      await deleteWizardDraft(draftId);
      wizardDrafts = wizardDrafts.filter((d) => d.id !== draftId);
    } catch (e) {
      console.error('Failed to delete draft:', e);
    }
  }

  $: visibleDrafts = filterVisibleDrafts(wizardDrafts, deployments);
  $: registryByBackend = indexCreatedRealmsByBackend(createdRealms);

  const SEARCH_FROM = 6;
  let realmQuery = '';
  let realmFilter = 'all';
  $: realmRows = dashboardCards.map((card) => {
    const entry = card.cardKind === 'live' ? registryEntryForDeployment(card, registryByBackend) : null;
    const done = card.cardKind === 'live' && card.raw_status === 'completed';
    return { card, entry, done, status: realmStatus(card, entry, registryRead), visitUrl: done ? preferredVisitUrl(card, entry) : null };
  });
  $: realmFilters = ['all', ...REALM_FILTERS]
    .map((id) => ({ id, count: filterRealmRows(realmRows, '', id).length }))
    .filter(({ count }) => count > 0);
  $: searchable = realmRows.length >= SEARCH_FROM;
  $: if (!searchable) realmQuery = '';
  $: if (!searchable || !realmFilters.some(({ id }) => id === realmFilter)) realmFilter = 'all';
  $: shownRows = filterRealmRows(realmRows, realmQuery, realmFilter);

  let copyLabel = 'copy_principal';
  async function copyPrincipal() {
    try {
      await navigator.clipboard.writeText(userPrincipal.toText());
      copyLabel = 'copied';
    } catch {
      copyLabel = 'copy_failed';
    }
    setTimeout(() => (copyLabel = 'copy_principal'), 2000);
  }

  function closeRowMenus(event) {
    const escape = event.type === 'keydown';
    if (escape && event.key !== 'Escape') return;
    for (const menu of document.querySelectorAll('details.row-menu[open]')) {
      if (escape && menu.contains(document.activeElement)) menu.querySelector('summary').focus();
      if (escape || !menu.contains(event.target) || event.target.closest('.row-menu-items')) menu.open = false;
    }
  }

  function closeLeftMenu({ currentTarget, relatedTarget }) {
    if (relatedTarget && !currentTarget.contains(relatedTarget)) currentTarget.open = false;
  }

  function toggleJobHistory(deploymentId) {
    if (!deploymentId) return;
    expandedJobHistory = {
      ...expandedJobHistory,
      [deploymentId]: !expandedJobHistory[deploymentId],
    };
  }

  function jobHistoryStatusLabel(rawStatus) {
    const st = (rawStatus || '').toLowerCase();
    if (st === 'completed') return 'Complete';
    if (st === 'failed' || st === 'failed_verification') return 'Failed';
    if (st === 'cancelled') return 'Cancelled';
    if (ACTIVE_JOB_STATUSES.has(st)) return 'In progress';
    return rawStatus || 'Unknown';
  }

  function editDraftUrlForDeployment(deployment) {
    const draft = findDraftForDeployment(wizardDrafts, deployment);
    if (!draft) return '/deploy-gos';
    return `${draftResumeUrl(draft, DEPLOY_WIZARD_STEP)}&edit=1`;
  }

  async function retryFailedDeploymentJob(deployment) {
    if (!deployment?.deployment_id || retryingDeploymentId) return;
    const jobId = deployment.deployment_id;
    retryingDeploymentId = jobId;
    deploymentRetryError = null;
    try {
      const { retryFailedDeployment } = await import('$lib/installer-queue.js');
      await retryFailedDeployment(jobId);
      await loadDeployments();
    } catch (err) {
      console.error('Failed to retry deployment:', err);
      deploymentRetryError = err?.message || 'Failed to retry deployment.';
    } finally {
      retryingDeploymentId = null;
    }
  }

  function requestDeleteDeployment(deployment) {
    if (!deployment?.deployment_id || deletingDeploymentId) return;
    deleteConfirmDeployment = deployment;
  }

  function cancelDeleteDeployment() {
    deleteConfirmDeployment = null;
  }

  async function confirmDeleteDeployment() {
    const deployment = deleteConfirmDeployment;
    if (!deployment) return;
    const jobId = deployment.deployment_id;
    deletingDeploymentId = jobId;
    deploymentDeleteError = null;
    try {
      const { deleteDeploymentJob } = await import('$lib/installer-queue.js');
      await deleteDeploymentJob(jobId);
      deployments = deployments.filter((d) => d.deployment_id !== jobId);
      deleteConfirmDeployment = null;
      await loadWizardDrafts();
    } catch (err) {
      console.error('Failed to delete deployment:', err);
      deploymentDeleteError = err?.message || 'Failed to delete deployment.';
    } finally {
      deletingDeploymentId = null;
    }
  }

  function requestDestroyDeployment(deployment) {
    if (!deployment?.deployment_id || activeDestroys[deployment.deployment_id]) return;
    destroyConfirmDeployment = deployment;
  }

  function cancelDestroyDeployment() {
    destroyConfirmDeployment = null;
  }

  async function runDestroyForDeployment(deployment) {
    const jobId = deployment?.deployment_id;
    if (!jobId || !userPrincipal) return;

    activeDestroys = {
      ...activeDestroys,
      [jobId]: {
        deployment: { ...deployment },
        stageIndex: 0,
        startedAt: Date.now(),
        error: null,
        complete: false,
      },
    };

    try {
      const { destroyRealmJob } = await import('$lib/installer-queue.js');
      await destroyRealmJob(jobId, {
        backendCanisterId: deployment.backend_canister_id || '',
        onProgress: (update) => {
          const current = activeDestroys[jobId];
          if (!current) return;
          activeDestroys = {
            ...activeDestroys,
            [jobId]: {
              ...current,
              stageIndex: update.stageIndex ?? current.stageIndex,
              complete: update.complete ?? current.complete,
              error: null,
            },
          };
        },
      });

      const finished = activeDestroys[jobId];
      if (finished) {
        saveDestroyRecord(
          userPrincipal.toText(),
          deploymentToDestroyRecord(finished.deployment, Date.now()),
        );
        destroyRecords = loadDestroyRecords(userPrincipal.toText());
      }

      const { [jobId]: _removed, ...restDestroys } = activeDestroys;
      activeDestroys = restDestroys;
      const { [jobId]: _stage, ...restStages } = deploymentRealmStages;
      deploymentRealmStages = restStages;

      await loadWizardDrafts();
      await loadDeployments();
    } catch (err) {
      console.error('Failed to destroy realm:', err);
      const current = activeDestroys[jobId];
      if (current) {
        activeDestroys = {
          ...activeDestroys,
          [jobId]: {
            ...current,
            error: err?.message || 'Failed to destroy realm.',
          },
        };
      }
    }
  }

  function confirmDestroyDeployment() {
    const deployment = destroyConfirmDeployment;
    if (!deployment) return;
    destroyConfirmDeployment = null;
    deploymentDestroyError = null;
    runDestroyForDeployment(deployment);
  }

  function dismissDestroyedCard(deployment) {
    const jobId = deployment?.deployment_id;
    if (!jobId || !userPrincipal || dismissingDestroyedId) return;
    dismissingDestroyedId = jobId;
    dismissDestroyRecord(userPrincipal.toText(), jobId);
    destroyRecords = loadDestroyRecords(userPrincipal.toText());
    dismissingDestroyedId = null;
  }

  function retryDestroyDeployment(deployment) {
    const last = activeDestroys[deployment?.deployment_id];
    if (!deployment?.deployment_id || (last && !last.error)) return;
    deploymentDestroyError = null;
    runDestroyForDeployment(deployment);
  }

  async function loadDeploymentRealmStages(rows = deployments) {
    try {
      const { fetchDeploymentRealmStages } = await import('$lib/realm-stage-client.js');
      deploymentRealmStages = await fetchDeploymentRealmStages(rows);
    } catch (err) {
      console.warn('Failed to load realm stages:', err);
      deploymentRealmStages = {};
    }
  }

  async function loadDeployments() {
    if (!userPrincipal) return;
    loadingDeployments = true;
    try {
      const { fetchDeploymentJobsFromInstaller, prepareDashboardDeploymentRows } = await import(
        '$lib/installer-queue.js'
      );
      const jobs = await fetchDeploymentJobsFromInstaller();
      const { rawJobs, deployments: rows } = prepareDashboardDeploymentRows(
        jobs,
        userPrincipal.toText(),
      );
      rawDeploymentJobs = rawJobs;
      deployments = rows;
      await loadDeploymentRealmStages(deployments);
      await refreshRegistryEntries({ refreshCredits: false });
    } catch (err) {
      console.error('Failed to load deployments:', err);
      if (!deployments.length) deployments = [];
    } finally {
      loadingDeployments = false;
    }
  }

  function startDeploymentPolling() {
    // Poll every 10 seconds for deployment status updates
    deploymentPollInterval = setInterval(async () => {
      const hasActiveOrFailed = deployments.some((d) => {
        const st = (d.raw_status || '').toLowerCase();
        return d.progress?.isActive || st === 'failed';
      });
      if (hasActiveOrFailed) {
        await loadDeployments();
        await loadWizardDrafts();
      }
    }, 10000);
  }

  function toTimestampMs(value) {
    if (value == null || value === '') return null;
    const n = typeof value === 'bigint' ? Number(value) : Number(value);
    if (!Number.isFinite(n) || n <= 0) return null;
    // nat64 seconds vs millisecond epoch
    return n > 1e12 ? n : n * 1000;
  }

  function formatDate(dateValue) {
    const ms = toTimestampMs(dateValue);
    if (ms == null) {
      if (typeof dateValue === 'string' && dateValue.trim()) {
        const parsed = Date.parse(dateValue);
        if (!Number.isNaN(parsed)) return new Date(parsed).toLocaleString();
        return dateValue;
      }
      return '';
    }
    return new Date(ms).toLocaleString();
  }

  function formatDay(dateValue, language) {
    const ms = toTimestampMs(dateValue);
    return ms == null ? '' : new Date(ms).toLocaleDateString(language || undefined, { dateStyle: 'medium' });
  }

  async function loadInvitation(iiBypass) {
    const { backend, getAuthenticatedRegistryActor } = await import('$lib/canisters.js');
    ({ invitationMode, activated: principalActivated, unreadable: activationUnreadable } = await loadInvitationState(
      backend,
      getAuthenticatedRegistryActor,
      userPrincipal.toText(),
      iiBypass,
    ));
  }

  async function handleRedeemInvitation() {
    if (!userPrincipal || !invitationCode.trim()) return;

    invitationLoading = true;
    invitationError = null;
    invitationSuccess = null;

    try {
      const { getAuthenticatedRegistryActor } = await import('$lib/canisters.js');
      const actor = await getAuthenticatedRegistryActor();
      const result = await actor.redeem_invitation_code(normalizeInvitationCode(invitationCode));
      if (!result?.Ok) {
        invitationError = result?.Err || 'Invalid invitation code';
        return;
      }
      invitationSuccess = result.Ok;
      invitationCode = '';
      principalActivated = true;
      await loadCredits();
    } catch (err) {
      console.error('Invitation redemption failed:', err);
      invitationError = 'Failed to redeem the invitation code. Please try again.';
    } finally {
      invitationLoading = false;
    }
  }

  async function loadVouchers() {
    if (!userPrincipal) return;
    try {
      const { getAuthenticatedRegistryActor } = await import('$lib/canisters.js');
      const actor = await getAuthenticatedRegistryActor();
      const raw = await actor.my_voucher_redemptions();
      const parsed = JSON.parse(raw || '[]');
      redeemedVouchers = Array.isArray(parsed) ? parsed : [];
    } catch (err) {
      console.error('Failed to load vouchers:', err);
    }
  }

  async function handleRedeemVoucher() {
    if (!userPrincipal || !voucherCode.trim()) return;
    
    voucherLoading = true;
    voucherError = null;
    voucherSuccess = null;
    
    try {
      const { getAuthenticatedRegistryActor } = await import('$lib/canisters.js');
      const actor = await getAuthenticatedRegistryActor();
      const raw = await actor.redeem_voucher(voucherCode.trim());
      const data = JSON.parse(raw || '{}');
      if (!data.success) {
        voucherError = data.error || data.message || 'Failed to redeem voucher';
        return;
      }
      
      voucherSuccess = data.message;
      voucherCode = '';
      if (data.balance != null) {
        balance = Number(data.balance);
      }
      await Promise.all([loadCredits(), loadVouchers()]);
      
    } catch (err) {
      console.error('Voucher redemption failed:', err);
      voucherError = 'Failed to redeem voucher. Please try again.';
    } finally {
      voucherLoading = false;
    }
  }

  async function handleTopUp() {
    if (!canStartCardCheckout(cardBillingOptions)) return;
    if (!userPrincipal || topUpAmount < 1 || topUpAmount > 50) return;
    
    topUpLoading = true;
    topUpError = null;
    
    try {
      const { buildBillingIdentityPayload, II_REQUIRED_MESSAGE } = await import('$lib/ii-proof.js');
      let billingExtras;
      try {
        billingExtras = await buildBillingIdentityPayload();
      } catch (err) {
        topUpError = err?.message === II_REQUIRED_MESSAGE ? II_REQUIRED_MESSAGE : (err?.message || II_REQUIRED_MESSAGE);
        return;
      }

      const response = await fetch(`${BILLING_SERVICE_URL}/checkout/create-session`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          principal_id: userPrincipal.toText(),
          amount: topUpAmount,
          ...billingExtras,
        }),
      });
      
      if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || 'Failed to create checkout session');
      }
      
      const data = await response.json();
      
      // Redirect to Stripe checkout
      window.location.href = data.checkout_url;
    } catch (err) {
      console.error('Top-up failed:', err);
      topUpError = err.message;
    } finally {
      topUpLoading = false;
    }
  }
</script>

<svelte:head>
  <title>{$_('dashboard.title')} | Realms</title>
</svelte:head>

<svelte:window on:click={closeRowMenus} on:keydown={closeRowMenus} />

<div class="dashboard-page">
  <div class="dashboard-container">
    <!-- Header -->
    <header class="dashboard-header">
      <a href="/" class="back-link">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M19 12H5M12 19l-7-7 7-7"/>
        </svg>
        {$_('dashboard.back_to_realms')}
      </a>
      <div class="title-row">
        <h1>{$_('dashboard.title')}</h1>
        {#if !loading}
          <a href="/deploy-gos" class="create-realm-btn">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M12 5v14M5 12h14"/>
            </svg>
            Create Realm
          </a>
        {/if}
      </div>
      {#if userPrincipal}
        <div class="principal-display">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
            <circle cx="12" cy="7" r="4"></circle>
          </svg>
          <span class="principal-text">{userPrincipal.toText()}</span>
          <button type="button" class="copy-btn" aria-live="polite" on:click={copyPrincipal}>
            {$_(`dashboard.${copyLabel}`)}
          </button>
        </div>
      {/if}
    </header>

    {#if loading}
      <div class="loading-container">
        <div class="spinner"></div>
        <p>{$_('dashboard.loading')}</p>
      </div>
    {:else}
      {#if pendingInvitation}
        <div class="invitation-request">
          <RequestInvitationButton />
        </div>
      {/if}

      <!-- Tabs -->
      <div class="tabs">
        <button 
          class="tab" 
          class:active={activeTab === 'realms'}
          on:click={() => activeTab = 'realms'}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path>
            <polyline points="9 22 9 12 15 12 15 22"></polyline>
          </svg>
          {$_('dashboard.realms_tab')}
        </button>
        <button 
          class="tab" 
          class:active={activeTab === 'billing'}
          on:click={() => activeTab = 'billing'}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="2" y="5" width="20" height="14" rx="2" ry="2"></rect>
            <line x1="2" y1="10" x2="22" y2="10"></line>
          </svg>
          {$_('dashboard.billing_tab')}
        </button>
        <button
          class="tab"
          class:active={activeTab === 'connect'}
          on:click={() => activeTab = 'connect'}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M10.5 13.5a5 5 0 0 0 7.07 0l2-2a5 5 0 0 0-7.07-7.07l-1.15 1.14"></path>
            <path d="M13.5 10.5a5 5 0 0 0-7.07 0l-2 2a5 5 0 0 0 7.07 7.07l1.14-1.14"></path>
          </svg>
          {$_('dashboard.connect_tab', { default: 'Connect an AI agent' })}
        </button>
      </div>

      <!-- Tab Content -->
      <div class="tab-content">
        {#if activeTab === 'billing'}
          <div class="credits-section">
            <!-- Balance Card -->
            <div class="balance-card">
              <div class="balance-label">{$_('dashboard.current_balance')}</div>
              {#if loadingCredits}
                <div class="balance-loading"></div>
              {:else if balance === null}
                <div class="balance-value" data-testid="balance-unreadable">—</div>
                <div class="balance-unit">Your balance could not be read.
                  <button type="button" class="retry-btn" on:click={loadCredits}>Try again</button></div>
              {:else}
                <div class="balance-value">{balance}</div>
              {/if}
              {#if balance !== null || loadingCredits}
                <div class="balance-unit">{$_('dashboard.credits_unit')}</div>
              {/if}
            </div>

            <div class="usage-summary">
              <div class="usage-stat">
                <span class="usage-label">{$_('dashboard.spent_this_month')}</span>
                {#if loadingCredits}
                  <span class="usage-value loading">—</span>
                {:else if spentThisMonth === null}
                  <span class="usage-value">—</span>
                {:else}
                  <span class="usage-value">{spentThisMonth} {$_('dashboard.credits_unit')}</span>
                {/if}
              </div>
              <div class="usage-stat">
                <span class="usage-label">{$_('dashboard.predicted_this_month')}</span>
                {#if loadingCredits}
                  <span class="usage-value loading">—</span>
                {:else if predictedThisMonth === null}
                  <span class="usage-value">—</span>
                {:else}
                  <span class="usage-value">{predictedThisMonth} {$_('dashboard.credits_unit')}</span>
                {/if}
              </div>
            </div>

            {#if pendingInvitation}
            <!-- Invitation code: replaces the voucher box until the account is activated -->
            <div class="voucher-section">
              <h3>Enter your invitation code</h3>
              <p class="voucher-description">An invitation code activates your account and adds its credits.</p>
              
              <div class="voucher-form">
                <div class="voucher-input-group">
                  <input 
                    type="text" 
                    bind:value={invitationCode}
                    placeholder="Enter your invitation code"
                    class="voucher-input"
                    class:error={invitationError}
                    disabled={invitationLoading}
                  />
                  <button 
                    class="voucher-btn"
                    on:click={handleRedeemInvitation}
                    disabled={invitationLoading || !invitationCode.trim()}
                  >
                    {#if invitationLoading}
                      <div class="btn-spinner"></div>
                    {:else}
                      Redeem
                    {/if}
                  </button>
                </div>
                
                {#if invitationError}
                  <div class="error-message">{invitationError}</div>
                {/if}
              </div>
            </div>
            {:else if principalActivated !== null}
            {#if activationUnreadable}
              <p class="voucher-description" data-testid="activation-unreadable">Your invitation status could not be
                read. The registry checks it when you launch a realm.</p>
            {/if}
            <!-- The invitation box unmounts once the code works, so its message shows here -->
            {#if invitationSuccess}
              <div class="success-message">{invitationSuccess}</div>
            {/if}
            <!-- Voucher Redemption Section -->
            <div class="voucher-section">
              <h3>Redeem Voucher</h3>
              <p class="voucher-description">Have a voucher code? Enter it below to redeem credits.</p>
              
              <div class="voucher-form">
                <div class="voucher-input-group">
                  <input 
                    type="text" 
                    bind:value={voucherCode}
                    placeholder="Enter voucher code"
                    class="voucher-input"
                    class:error={voucherError}
                    disabled={voucherLoading}
                  />
                  <button 
                    class="voucher-btn"
                    on:click={handleRedeemVoucher}
                    disabled={voucherLoading || !voucherCode.trim()}
                  >
                    {#if voucherLoading}
                      <div class="btn-spinner"></div>
                    {:else}
                      Redeem
                    {/if}
                  </button>
                </div>
                
                {#if voucherError}
                  <div class="error-message">{voucherError}</div>
                {/if}
                
                {#if voucherSuccess}
                  <div class="success-message">{voucherSuccess}</div>
                {/if}
              </div>
            </div>
            {/if}

            <!-- Top-up Section -->
            <div class="topup-section">
              <h3>{$_('dashboard.topup_title')}</h3>
              <p class="topup-description">
                {$_('dashboard.topup_description')}
                <a href="/faq" class="help-link" title="Learn more about credits" aria-label="Learn more about credits">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                    <circle cx="12" cy="12" r="10"></circle>
                    <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"></path>
                    <line x1="12" y1="17" x2="12.01" y2="17"></line>
                  </svg>
                </a>
              </p>
              
              <div class="topup-form">
                <div class="amount-input-group">
                  <label for="topup-amount">{$_('dashboard.topup_amount')}</label>
                  <div class="amount-controls">
                    <button 
                      class="amount-btn"
                      on:click={() => topUpAmount = Math.max(1, topUpAmount - 1)}
                      disabled={topUpAmount <= 1}
                    >−</button>
                    <input 
                      type="number" 
                      id="topup-amount"
                      bind:value={topUpAmount}
                      min="1"
                      max="50"
                      class="amount-input"
                    />
                    <button 
                      class="amount-btn"
                      on:click={() => topUpAmount = Math.min(50, topUpAmount + 1)}
                      disabled={topUpAmount >= 50}
                    >+</button>
                  </div>
                  <div class="amount-range">1 - 50 {$_('dashboard.credits_unit')}</div>
                </div>

                <div class="topup-summary">
                  <div class="summary-row">
                    <span>{$_('dashboard.topup_credits')}</span>
                    <span>{topUpAmount} {$_('dashboard.credits_unit')}</span>
                  </div>
                  <div class="summary-row total">
                    <span>{$_('dashboard.topup_total')}</span>
                    <span>${topUpAmount}.00 USD</span>
                  </div>
                </div>

                {#if topUpError}
                  <div class="error-message">{topUpError}</div>
                {/if}

                <button 
                  class="topup-btn"
                  on:click={handleTopUp}
                  disabled={cardBillingDisabled || topUpLoading || topUpAmount < 1 || topUpAmount > 50}
                >
                  {#if cardBillingDisabled}
                    {cardPayLabel}
                  {:else if topUpLoading}
                    <div class="btn-spinner"></div>
                    {$_('dashboard.processing')}
                  {:else}
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <rect x="1" y="4" width="22" height="16" rx="2" ry="2"></rect>
                      <line x1="1" y1="10" x2="23" y2="10"></line>
                    </svg>
                    {cardPayLabel}
                  {/if}
                </button>
                {#if cardBillingDisabled}
                  <p class="topup-unavailable">{CARD_PAY_UNAVAILABLE_COPY}</p>
                {/if}
              </div>
            </div>

            <!-- Redeemed Vouchers -->
            {#if redeemedVouchers.length > 0}
              <div class="history-section">
                <h3>Redeemed Vouchers</h3>
                <ul class="purchase-list">
                  {#each redeemedVouchers as voucher}
                    <li class="purchase-item">
                      <div class="purchase-info">
                        <span class="purchase-amount">+{voucher.credits} {$_('dashboard.credits_unit')}</span>
                        <span class="purchase-date">{voucher.redeemed_at ? new Date(voucher.redeemed_at * 1000).toLocaleString() : ''}</span>
                      </div>
                      <span class="voucher-badge">Used</span>
                    </li>
                  {/each}
                </ul>
              </div>
            {/if}

            <!-- Purchase History -->
            <div class="history-section">
              <h3>{$_('dashboard.purchase_history')}</h3>
              {#if loadingCredits}
                <div class="loading-placeholder"></div>
              {:else if purchases.length === 0 && redeemedVouchers.length === 0}
                <div class="empty-state">
                  <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1">
                    <rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect>
                    <line x1="8" y1="21" x2="16" y2="21"></line>
                    <line x1="12" y1="17" x2="12" y2="21"></line>
                  </svg>
                  <p>{$_('dashboard.no_purchases')}</p>
                </div>
              {:else if purchases.length > 0}
                <ul class="purchase-list">
                  {#each purchases as purchase}
                    <li class="purchase-item">
                      <div class="purchase-info">
                        <span class="purchase-amount">+{purchase.amount} {$_('dashboard.credits_unit')}</span>
                        <span class="purchase-date">{formatDate(purchase.date)}</span>
                      </div>
                      <span class="purchase-price">${purchase.price}</span>
                    </li>
                  {/each}
                </ul>
              {:else}
                <p class="no-purchases-note">No purchases yet</p>
              {/if}
            </div>
          </div>

        {:else if activeTab === 'realms'}
          <div class="realms-section">
            {#if visibleDrafts.length > 0}
              <section class="realms-group">
                <h3>Drafts <span class="count">{visibleDrafts.length}</span></h3>
                <ul class="realm-rows">
                  {#each visibleDrafts as draft (draft.id)}
                    <li class="realm-row">
                      <div class="row-main">
                        <div class="row-info">
                          <span class="row-name">{draft.realm_name || 'Untitled Realm'}</span>
                          <span class="row-meta">
                            Step: {wizardStepLabel(draft.current_step)}
                            {#if draft.deploy_version}· v{draft.deploy_version}{/if}
                            · <span title={formatDate(draft.updated_at)}>{formatDay(draft.updated_at, $locale)}</span>
                          </span>
                        </div>
                        <div class="row-actions">
                          <a href={draftResumeUrl(draft)} class="row-btn primary">Resume</a>
                          <button type="button" class="row-link" on:click={() => deleteDraft(draft.id)}>Delete</button>
                        </div>
                      </div>
                    </li>
                  {/each}
                </ul>
              </section>
            {/if}

            <section class="realms-group">
              <div class="realms-toolbar">
                <h3>{$_('dashboard.your_realms')} <span class="count" role="status">{shownRows.length === realmRows.length ? realmRows.length || '' : `${shownRows.length} / ${realmRows.length}`}</span></h3>
                {#if searchable}
                  <input
                    type="search"
                    class="realm-search"
                    bind:value={realmQuery}
                    placeholder={$_('dashboard.search_realms')}
                    aria-label={$_('dashboard.search_realms')}
                  />
                {/if}
              </div>
              {#if searchable}
                <div class="realm-filters" role="group" aria-label={$_('dashboard.filter_label')}>
                  {#each realmFilters as { id, count } (id)}
                    <button type="button" class="filter-chip" aria-pressed={realmFilter === id} on:click={() => (realmFilter = id)}>
                      {$_(`dashboard.filter_${id}`)} <span class="count">{count}</span>
                    </button>
                  {/each}
                </div>
              {/if}
              {#each [deploymentDeleteError, deploymentRetryError, deploymentDestroyError].filter(Boolean) as error}
                <p class="deployment-delete-error" role="alert">{error}</p>
              {/each}

              {#if realmRows.length === 0}
                {#if loadingDeployments}
                  <div class="loading-placeholder"></div>
                {:else}
                  <div class="empty-state compact"><p>{$_('dashboard.no_realms_yet')}</p></div>
                {/if}
              {:else if shownRows.length === 0}
                <div class="empty-state compact"><p>{$_('dashboard.no_realms_match')}</p></div>
              {/if}
              <ul class="realm-rows">
                {#each shownRows as { card, entry, done, status, visitUrl } (card.deployment_id)}
                  {@const live = card.cardKind === 'live'}
                  {@const failed = live && isFailedDeployment(card)}
                  {@const stage = done ? deploymentRealmStages[card.deployment_id] : null}
                  {@const inSetup = !!entry && isRealmInSetup(entry)}
                  {@const destroyable = live && canDestroyRealm(card, stage)}
                  {@const progress = card.destroyProgress || card.progress}
                  <li class="realm-row" class:destroyed={card.cardKind === 'destroyed'}>
                    <div class="row-main">
                      <div class="row-info">
                        <div class="row-title">
                          <span class="row-name">{card.realm_name}</span>
                          <span class="status-pill {status.group}">{$_(status.label)}</span>
                        </div>
                        <span class="row-meta">
                          <span title={formatDate(card.destroyed_at || card.created_at)}>{formatDay(card.destroyed_at || card.created_at, $locale)}</span>
                          {#if stage}· {stageLabel(stage)} stage{/if}
                          {#if entry?.unlisted === true}· <span class="hint" title={$_('dashboard.unlisted_hint')}>{$_('dashboard.unlisted')}</span>{/if}
                          {#if live && card.earlier_deploy_count > 0}
                            · <button
                              type="button"
                              class="deployment-history-toggle"
                              title={$_(expandedJobHistory[card.deployment_id] ? 'dashboard.hide_earlier_jobs' : 'dashboard.show_earlier_jobs')}
                              aria-expanded={!!expandedJobHistory[card.deployment_id]}
                              on:click={() => toggleJobHistory(card.deployment_id)}
                            >{card.earlier_deploy_count} earlier redeploy{card.earlier_deploy_count === 1 ? '' : 's'}</button>
                          {/if}
                        </span>
                      </div>

                      <div class="row-actions">
                        {#if visitUrl}
                          <a href={visitUrl} target="_blank" rel="noopener noreferrer" class="visit-btn row-btn" class:primary={inSetup}>
                            {inSetup ? 'Continue setup →' : 'Visit Realm →'}
                          </a>
                        {:else if failed && !card.progress?.isBlocked}
                          <button type="button" class="row-btn" disabled={retryingDeploymentId === card.deployment_id} on:click={() => retryFailedDeploymentJob(card)}>
                            {retryingDeploymentId === card.deployment_id ? 'Retrying…' : 'Retry deploy'}
                          </button>
                        {:else if card.cardKind === 'destroy_failed'}
                          <button type="button" class="row-btn" on:click={() => retryDestroyDeployment(card)}>{$_('dashboard.destroy_failed_retry')}</button>
                        {:else if card.cardKind === 'destroyed'}
                          <button type="button" class="row-link" disabled={dismissingDestroyedId === card.deployment_id} on:click={() => dismissDestroyedCard(card)}>
                            {$_('dashboard.remove_destroyed_realm')}
                          </button>
                        {/if}
                        {#if live}
                          <a href={deploymentJobUrl(card.deployment_id)} class="track-btn row-link">
                            {card.progress?.isActive ? 'Track deployment →' : 'View details →'}
                          </a>
                        {/if}
                        {#if failed || destroyable}
                          <details class="row-menu" on:focusout={closeLeftMenu}>
                            <summary aria-label="{$_('dashboard.more_actions')}: {card.realm_name}">⋯</summary>
                            <div class="row-menu-items">
                              {#if failed}
                                <a href={editDraftUrlForDeployment(card)}>Edit draft</a>
                                <button type="button" class="delete-deployment-btn" disabled={deletingDeploymentId === card.deployment_id} on:click={() => requestDeleteDeployment(card)}>
                                  {$_('dashboard.remove_failed_job')}
                                </button>
                              {:else}
                                <button type="button" class="delete-deployment-btn" disabled={!!activeDestroys[card.deployment_id]} on:click={() => requestDestroyDeployment(card)}>
                                  {$_('dashboard.destroy_live_realm')}
                                </button>
                              {/if}
                            </div>
                          </details>
                        {:else}
                          <span class="row-menu-space"></span>
                        {/if}
                      </div>
                    </div>

                    {#if progress?.isFailed}
                      {#if progress.error}<p class="row-error">{progress.error}</p>{/if}
                    {:else if progress && !progress.isComplete}
                      <DeploymentProgress
                        progress={{ ...progress, backendCanisterId: '', frontendCanisterId: '' }}
                        variant={card.cardKind === 'destroying' ? 'full' : 'compact'}
                      />
                    {/if}
                    {#if !live}
                      <p class="row-meta row-ids">
                        {#if card.backend_canister_id}Backend: {card.backend_canister_id} · {/if}Job: {card.deployment_id}
                      </p>
                    {/if}
                    {#if failed && card.progress?.isBlocked}
                      <p class="row-meta">
                        Retry unavailable: this deployment is blocked on a platform permission the installer cannot grant itself.
                      </p>
                    {/if}
                    {#if expandedJobHistory[card.deployment_id] && card.earlier_jobs?.length}
                      <ul class="deployment-history-list">
                        {#each card.earlier_jobs as job (job.deployment_id)}
                          <li class="deployment-history-item">
                            <a href={deploymentJobUrl(job.deployment_id)} class="deployment-history-link">{job.deployment_id}</a>
                            <span class="deployment-history-status">{jobHistoryStatusLabel(job.raw_status)}</span>
                            <span class="deployment-history-date">{formatDate(job.created_at)}</span>
                          </li>
                        {/each}
                      </ul>
                    {/if}
                  </li>
                {/each}
              </ul>
            </section>
          </div>

        {:else if activeTab === 'connect'}
          <ConnectAgent
            principal={userPrincipal ? userPrincipal.toText() : ''}
            showTokens={$page.url.searchParams.has('tokens')}
          />
        {/if}
      </div>
    {/if}
  </div>

  <ConfirmModal
    open={!!deleteConfirmDeployment}
    title={$_('dashboard.remove_failed_job_title')}
    message={deleteConfirmDeployment
      ? `${$_('dashboard.remove_failed_job_confirm')} (${deleteConfirmDeployment.realm_name || deleteConfirmDeployment.deployment_id})`
      : $_('dashboard.remove_failed_job_confirm')}
    confirmLabel={$_('dashboard.remove_failed_job')}
    cancelLabel="Cancel"
    variant="danger"
    loading={!!deletingDeploymentId}
    on:cancel={cancelDeleteDeployment}
    on:confirm={confirmDeleteDeployment}
  />

  <ConfirmModal
    open={!!destroyConfirmDeployment}
    title={$_('dashboard.destroy_live_realm_title')}
    message={destroyConfirmDeployment
      ? `${$_('dashboard.destroy_live_realm_confirm')} (${destroyConfirmDeployment.realm_name || destroyConfirmDeployment.deployment_id})`
      : $_('dashboard.destroy_live_realm_confirm')}
    confirmLabel={$_('dashboard.destroy_live_realm')}
    cancelLabel="Cancel"
    variant="danger"
    on:cancel={cancelDestroyDeployment}
    on:confirm={confirmDestroyDeployment}
  />
</div>

<style>
  .dashboard-page {
    min-height: 100vh;
    background: #FAFAFA;
    padding: 2rem;
  }

  .dashboard-container {
    max-width: 800px;
    margin: 0 auto;
  }

  .dashboard-header {
    margin-bottom: 2rem;
  }

  .back-link {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    color: #525252;
    text-decoration: none;
    font-size: 0.875rem;
    margin-bottom: 1rem;
    transition: color 0.15s ease;
  }

  .back-link:hover {
    color: #171717;
  }

  .title-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    margin-bottom: 0.75rem;
  }

  .dashboard-header h1 {
    font-size: 2rem;
    font-weight: 700;
    color: #171717;
    margin: 0;
  }

  .principal-display {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-family: monospace;
    font-size: 0.75rem;
    color: #525252;
    overflow: hidden;
  }

  .principal-text {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .copy-btn {
    flex-shrink: 0;
    padding: 0.125rem 0.5rem;
    border: 1px solid #D4D4D4;
    border-radius: 0.375rem;
    background: #FFFFFF;
    color: #525252;
    font-size: 0.75rem;
    cursor: pointer;
  }

  .copy-btn:hover {
    background: #F5F5F5;
  }

  .loading-container {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 4rem;
    color: #525252;
  }

  .spinner {
    width: 40px;
    height: 40px;
    border: 3px solid #E5E5E5;
    border-top-color: #171717;
    border-radius: 50%;
    animation: spin 1s linear infinite;
  }

  @keyframes spin {
    to { transform: rotate(360deg); }
  }

  .invitation-request {
    display: flex;
    justify-content: flex-end;
    margin-bottom: 1rem;
  }

  .tabs {
    display: flex;
    gap: 0.5rem;
    border-bottom: 1px solid #E5E5E5;
    margin-bottom: 1.5rem;
  }

  .tab {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.75rem 1.5rem;
    border: none;
    background: none;
    color: #525252;
    font-size: 0.875rem;
    font-weight: 500;
    cursor: pointer;
    border-bottom: 2px solid transparent;
    margin-bottom: -1px;
    transition: all 0.15s ease;
  }

  .tab:hover {
    color: #171717;
  }

  .tab.active {
    color: #171717;
    border-bottom-color: #171717;
  }

  .tab-content {
    background: #FFFFFF;
    border-radius: 1rem;
    padding: 1.5rem;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  }

  /* Credits Section */
  .balance-card {
    background: #FFFFFF;
    color: #171717;
    border: 1px solid #E5E5E5;
    padding: 2rem;
    border-radius: 1rem;
    text-align: center;
    margin-bottom: 2rem;
  }

  .balance-label {
    font-size: 0.875rem;
    color: #737373;
    margin-bottom: 0.5rem;
  }

  .balance-value {
    font-size: 3rem;
    font-weight: 700;
    line-height: 1;
    margin-bottom: 0.25rem;
    color: #171717;
  }

  .balance-unit {
    font-size: 0.875rem;
    color: #737373;
  }

  .usage-summary {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 1rem;
    margin-bottom: 2rem;
  }

  .usage-stat {
    background: #F5F5F5;
    border-radius: 0.75rem;
    padding: 1rem 1.25rem;
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  .usage-label {
    font-size: 0.8125rem;
    color: #737373;
  }

  .usage-value {
    font-size: 1.25rem;
    font-weight: 600;
    color: #171717;
  }

  .usage-value.loading {
    color: #A3A3A3;
  }

  .balance-loading {
    width: 60px;
    height: 48px;
    background: #E5E5E5;
    border-radius: 0.5rem;
    margin: 0 auto;
    animation: pulse 1.5s ease-in-out infinite;
  }

  @keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.5; }
  }

  /* Top-up Section */
  .topup-section {
    background: #F5F5F5;
    border-radius: 1rem;
    padding: 1.5rem;
    margin-bottom: 2rem;
  }

  .topup-section h3 {
    font-size: 1.125rem;
    font-weight: 600;
    color: #171717;
    margin: 0 0 0.5rem 0;
  }

  .topup-description {
    color: #525252;
    font-size: 0.875rem;
    margin: 0 0 1.5rem 0;
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .help-link {
    display: inline-flex;
    align-items: center;
    color: #737373;
    transition: color 0.15s ease;
  }

  .help-link:hover {
    color: #171717;
  }

  .topup-form {
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
  }

  .amount-input-group {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .amount-input-group label {
    font-size: 0.875rem;
    font-weight: 500;
    color: #171717;
  }

  .amount-controls {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  /* "Try again" under a balance that could not be read: the amount buttons' look. */
  .retry-btn {
    margin-left: 0.5rem;
    padding: 0.25rem 0.75rem;
    border: 1px solid #E5E5E5;
    background: #FFFFFF;
    border-radius: 0.5rem;
    font-size: 0.8125rem;
    color: #171717;
    cursor: pointer;
    transition: all 0.15s ease;
  }

  .retry-btn:hover {
    background: #F5F5F5;
  }

  .amount-btn {
    width: 40px;
    height: 40px;
    border: 1px solid #E5E5E5;
    background: #FFFFFF;
    border-radius: 0.5rem;
    font-size: 1.25rem;
    color: #171717;
    cursor: pointer;
    transition: all 0.15s ease;
  }

  .amount-btn:hover:not(:disabled) {
    background: #F5F5F5;
  }

  .amount-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .amount-input {
    width: 100px;
    height: 40px;
    border: 1px solid #E5E5E5;
    border-radius: 0.5rem;
    text-align: center;
    font-size: 1.125rem;
    font-weight: 600;
    color: #171717;
  }

  .amount-input:focus {
    outline: none;
    border-color: #171717;
  }

  .amount-range {
    font-size: 0.75rem;
    color: #737373;
  }

  .topup-summary {
    background: #FFFFFF;
    border-radius: 0.5rem;
    padding: 1rem;
  }

  .summary-row {
    display: flex;
    justify-content: space-between;
    padding: 0.5rem 0;
    font-size: 0.875rem;
    color: #525252;
  }

  .summary-row.total {
    border-top: 1px solid #E5E5E5;
    margin-top: 0.5rem;
    padding-top: 1rem;
    font-weight: 600;
    color: #171717;
    font-size: 1rem;
  }

  .error-message {
    background: #FEE2E2;
    color: #DC2626;
    padding: 0.75rem 1rem;
    border-radius: 0.5rem;
    font-size: 0.875rem;
  }

  .success-message {
    background: #D1FAE5;
    color: #059669;
    padding: 0.75rem 1rem;
    border-radius: 0.5rem;
    font-size: 0.875rem;
  }

  /* Voucher Section */
  .voucher-section {
    background: #F0FDF4;
    border: 1px solid #BBF7D0;
    border-radius: 1rem;
    padding: 1.5rem;
    margin-bottom: 2rem;
  }

  .voucher-section h3 {
    font-size: 1.125rem;
    font-weight: 600;
    color: #171717;
    margin: 0 0 0.5rem 0;
  }

  .voucher-description {
    color: #525252;
    font-size: 0.875rem;
    margin: 0 0 1rem 0;
  }

  .voucher-form {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }

  .voucher-input-group {
    display: flex;
    gap: 0.5rem;
  }

  .voucher-input {
    flex: 1;
    height: 44px;
    border: 1px solid #E5E5E5;
    border-radius: 0.5rem;
    padding: 0 1rem;
    font-size: 1rem;
    text-transform: uppercase;
    background: #FFFFFF;
  }

  .voucher-input:focus {
    outline: none;
    border-color: #22C55E;
  }

  .voucher-input.error {
    border-color: #DC2626;
  }

  .voucher-input:disabled {
    background: #F5F5F5;
  }

  .voucher-btn {
    height: 44px;
    padding: 0 1.5rem;
    background: #22C55E;
    color: #FFFFFF;
    border: none;
    border-radius: 0.5rem;
    font-size: 0.875rem;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.15s ease;
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 100px;
  }

  .voucher-btn:hover:not(:disabled) {
    background: #16A34A;
  }

  .voucher-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .voucher-badge {
    padding: 0.25rem 0.75rem;
    border-radius: 1rem;
    font-size: 0.75rem;
    font-weight: 500;
    background: #F5F5F5;
    color: #737373;
  }

  .no-purchases-note {
    color: #737373;
    font-size: 0.875rem;
    text-align: center;
    padding: 1rem;
    margin: 0;
  }

  .topup-btn {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.5rem;
    width: 100%;
    padding: 1rem;
    background: #171717;
    color: #FFFFFF;
    border: none;
    border-radius: 0.5rem;
    font-size: 1rem;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.15s ease;
  }

  .topup-btn:hover:not(:disabled) {
    background: #404040;
  }

  .topup-btn:disabled {
    background: #E5E5E5;
    color: #737373;
    cursor: not-allowed;
  }

  .topup-unavailable {
    margin: 0.5rem 0 0;
    text-align: center;
    font-size: 0.875rem;
    color: #737373;
  }

  .btn-spinner {
    width: 18px;
    height: 18px;
    border: 2px solid rgba(255, 255, 255, 0.3);
    border-top-color: #FFFFFF;
    border-radius: 50%;
    animation: spin 1s linear infinite;
  }

  /* History Section */
  .history-section h3,
  .realms-group h3 {
    font-size: 1rem;
    font-weight: 600;
    color: #171717;
    margin: 0 0 1rem 0;
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 2rem;
    color: #737373;
    text-align: center;
  }

  .empty-state svg {
    margin-bottom: 1rem;
    opacity: 0.5;
  }

  .empty-state p {
    margin: 0;
    font-size: 0.875rem;
  }

  .create-realm-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.625rem 1.25rem;
    background: #171717;
    color: #FFFFFF;
    border-radius: 0.5rem;
    text-decoration: none;
    font-size: 0.875rem;
    font-weight: 600;
    transition: background 0.15s ease;
  }

  .create-realm-btn:hover {
    background: #404040;
  }

  .loading-placeholder {
    height: 100px;
    background: #F5F5F5;
    border-radius: 0.5rem;
    animation: pulse 1.5s ease-in-out infinite;
  }

  .purchase-list {
    list-style: none;
    padding: 0;
    margin: 0;
  }

  .purchase-item {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 1rem;
    border-bottom: 1px solid #F5F5F5;
  }

  .purchase-item:last-child {
    border-bottom: none;
  }

  .purchase-info {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }

  .purchase-amount {
    font-weight: 600;
    color: #059669;
  }

  .purchase-date {
    font-size: 0.75rem;
    color: #737373;
    font-family: monospace;
  }

  .purchase-price {
    font-weight: 500;
    color: #171717;
  }

  /* Realms Section */
  .realms-group {
    margin-bottom: 2rem;
  }

  .realms-group:last-child {
    margin-bottom: 0;
  }

  .count {
    font-weight: 500;
    color: #737373;
  }

  .realms-toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    margin-bottom: 0.75rem;
  }

  .realms-toolbar h3 {
    margin: 0;
  }

  .realm-search {
    flex: 0 1 18rem;
    min-width: 0;
    padding: 0.5rem 0.75rem;
    border: 1px solid #D4D4D4;
    border-radius: 0.5rem;
    font: inherit;
    font-size: 0.875rem;
  }

  .realm-filters {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-bottom: 0.75rem;
  }

  .filter-chip {
    padding: 0.25rem 0.75rem;
    border: 1px solid #E5E5E5;
    border-radius: 999px;
    background: #FFFFFF;
    color: #525252;
    font-size: 0.8125rem;
    cursor: pointer;
  }

  .filter-chip:hover {
    border-color: #A3A3A3;
  }

  .filter-chip[aria-pressed='true'] {
    background: #171717;
    border-color: #171717;
    color: #FFFFFF;
  }

  .filter-chip[aria-pressed='true'] .count {
    color: #D4D4D4;
  }

  .empty-state.compact {
    padding: 1.5rem 0;
  }

  .realm-rows {
    list-style: none;
    padding: 0;
    margin: 0;
  }

  .realm-row {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    padding: 0.875rem 0;
    border-top: 1px solid #E5E5E5;
  }

  .realm-row.destroyed .row-name {
    color: #737373;
  }

  .row-main,
  .row-actions {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .row-main {
    justify-content: space-between;
  }

  .row-actions {
    flex-shrink: 0;
  }

  .row-info {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-width: 0;
  }

  .row-title {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.25rem 0.5rem;
  }

  .row-name {
    font-size: 1rem;
    font-weight: 600;
    color: #171717;
    overflow-wrap: anywhere;
  }

  .row-meta {
    margin: 0;
    font-size: 0.8125rem;
    color: #737373;
  }

  .row-ids {
    overflow-wrap: anywhere;
  }

  .row-error {
    margin: 0;
    font-size: 0.8125rem;
    color: #B91C1C;
    overflow-wrap: anywhere;
  }

  .hint {
    cursor: help;
    text-decoration: underline dotted;
    text-underline-offset: 2px;
  }

  .status-pill {
    padding: 0.125rem 0.5rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    white-space: nowrap;
    background: #F5F5F5;
    color: #525252;
  }

  .status-pill.live {
    background: #DCFCE7;
    color: #166534;
  }

  .status-pill.setup {
    background: #FEF3C7;
    color: #92400E;
  }

  .status-pill.progress {
    background: #DBEAFE;
    color: #1D4ED8;
  }

  .status-pill.failed {
    background: #FEE2E2;
    color: #B91C1C;
  }

  .row-btn {
    padding: 0.4375rem 0.75rem;
    border: 1px solid #D4D4D4;
    border-radius: 0.5rem;
    background: #FFFFFF;
    color: #171717;
    font-size: 0.8125rem;
    font-weight: 600;
    text-decoration: none;
    white-space: nowrap;
    cursor: pointer;
  }

  .row-btn:hover {
    background: #F5F5F5;
  }

  .row-btn.primary {
    background: #171717;
    border-color: #171717;
    color: #FFFFFF;
  }

  .row-btn.primary:hover {
    background: #404040;
  }

  .row-link {
    padding: 0;
    border: none;
    background: none;
    color: #525252;
    font-size: 0.8125rem;
    text-decoration: none;
    white-space: nowrap;
    cursor: pointer;
  }

  .row-link:hover {
    color: #171717;
    text-decoration: underline;
  }

  .row-btn:disabled,
  .row-link:disabled,
  .row-menu-items button:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .row-menu {
    position: relative;
  }

  .row-menu summary,
  .row-menu-space {
    display: block;
    width: 2rem;
    line-height: 2rem;
    text-align: center;
  }

  .row-menu summary {
    border-radius: 0.5rem;
    color: #525252;
    list-style: none;
    cursor: pointer;
  }

  .row-menu summary::-webkit-details-marker {
    display: none;
  }

  .row-menu summary:hover,
  .row-menu[open] summary {
    background: #F5F5F5;
  }

  .row-menu-items {
    position: absolute;
    right: 0;
    z-index: 10;
    min-width: 11rem;
    margin-top: 0.25rem;
    padding: 0.25rem;
    border: 1px solid #E5E5E5;
    border-radius: 0.5rem;
    background: #FFFFFF;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
  }

  .row-menu-items > * {
    display: block;
    box-sizing: border-box;
    width: 100%;
    padding: 0.5rem 0.75rem;
    border: none;
    border-radius: 0.375rem;
    background: none;
    color: #171717;
    font: inherit;
    font-size: 0.8125rem;
    text-align: left;
    text-decoration: none;
    cursor: pointer;
  }

  .row-menu-items > *:hover {
    background: #F5F5F5;
  }

  .row-menu-items .delete-deployment-btn,
  .deployment-delete-error {
    color: #B91C1C;
  }

  .deployment-delete-error {
    margin: 0 0 0.75rem;
    font-size: 0.8125rem;
  }

  .deployment-history-toggle {
    padding: 0;
    border: none;
    background: none;
    color: inherit;
    font: inherit;
    text-decoration: underline;
    text-underline-offset: 2px;
    cursor: pointer;
  }

  .deployment-history-list {
    list-style: none;
    margin: 0;
    padding: 0;
    border: 1px solid #E5E5E5;
    border-radius: 0.375rem;
    background: #FAFAFA;
    overflow: hidden;
  }

  .deployment-history-item {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto;
    gap: 0.5rem 0.75rem;
    align-items: center;
    padding: 0.5rem 0.625rem;
    font-size: 0.75rem;
    border-bottom: 1px solid #E5E5E5;
  }

  .deployment-history-item:last-child {
    border-bottom: none;
  }

  .deployment-history-link {
    font-family: ui-monospace, monospace;
    color: #2563EB;
    text-decoration: none;
    word-break: break-all;
  }

  .deployment-history-link:hover {
    text-decoration: underline;
  }

  .deployment-history-status {
    font-weight: 500;
    color: #525252;
    white-space: nowrap;
  }

  .deployment-history-date {
    color: #737373;
    white-space: nowrap;
    font-size: 0.6875rem;
  }

  @media (max-width: 350px) {
    .tab :global(svg) {
      display: none;
    }
  }

  /* Responsive */
  @media (max-width: 768px) {
    .dashboard-page {
      padding: 1rem;
    }

    .dashboard-header h1 {
      font-size: 1.5rem;
    }

    .balance-value {
      font-size: 2.5rem;
    }

    .tab {
      padding: 0.75rem 0.25rem;
    }

    .tab-content {
      padding: 1rem;
    }

    .row-main {
      flex-direction: column;
      align-items: stretch;
    }

    .row-menu,
    .row-menu-space {
      margin-left: auto;
    }

    .realm-search {
      flex-basis: 100%;
    }

    .topup-section {
      padding: 1rem;
    }

    .usage-summary {
      grid-template-columns: 1fr;
    }
  }
</style>
