<script>
  import { onDestroy, onMount } from 'svelte';
  import { browser } from '$app/environment';
  import { goto } from '$app/navigation';
  import { page } from '$app/stores';
  import DeploymentProgress from '$lib/components/DeploymentProgress.svelte';
  import RealmSubnet from '$lib/components/RealmSubnet.svelte';
  import DeploymentManifestPanel from '$lib/components/DeploymentManifestPanel.svelte';
  import { deploymentJobUrl, loadDeploymentRow, startDeploymentJobPolling } from '$lib/deployment-tracker.js';
  import { fetchDeploymentManifest } from '$lib/installer-queue.js';
  import { CONFIG } from '$lib/config.js';
  import { fetchCodexManifest } from '$lib/file-registry-client.js';
  import { parseDeploymentManifest } from '$lib/deployment-manifest-view.js';
  import { getDeploymentProgress } from '$lib/deployment-progress.js';
  import { rememberJobAttempt, uniqueErrorText } from '$lib/deployment-attempt-memory.js';
  import {
    findDraftForDeployment,
    draftResumeUrl,
    isFailedDeployment,
    canDestroyRealm,
    listWizardDrafts,
  } from '$lib/wizard-drafts.js';
  import { deleteDeploymentJob, destroyRealmJob } from '$lib/installer-queue.js';
  import { fetchRealmStage } from '$lib/realm-stage-client.js';
  import { stageLabel } from '$lib/realm-stages.js';
  import ConfirmModal from '$lib/components/ConfirmModal.svelte';
  import { getDestroyProgress, deploymentToDestroyRecord } from '$lib/realm-destroy-progress.js';
  import { saveDestroyRecord } from '$lib/realm-destroy-records.js';
  import { fetchRegistryEntry, isRealmInSetup, preferredVisitUrl } from '$lib/user-created-realms.js';
  import { _ } from 'svelte-i18n';

  let userPrincipal = null;
  let loading = true;
  let loadError = null;
  let deployment = null;
  let wizardDrafts = [];
  let deleting = false;
  let deleteError = null;
  let showDeleteConfirm = false;
  let destroying = false;
  let destroyError = null;
  let showDestroyConfirm = false;
  /** @type {{ stageIndex: number, startedAt: number, error?: string } | null} */
  let destroyState = null;
  let realmStage = null;
  /** Registry row for the deployed realm (its portal URL), once the job is complete. */
  let registryEntry = null;
  /** The realm's subnet, once RealmSubnet has read it. */
  let deploymentSubnet = '';
  let stopPolling = () => {};
  let manifestRaw = null;
  let manifestLoading = false;
  let manifestError = null;
  let liveTotalDurationLabel = '';
  /** @type {string[]} */
  let codexDependencies = [];

  async function loadCodexDependencies() {
    const manifest = parseDeploymentManifest(manifestRaw);
    const pkg = manifest?.realm?.codex?.package;
    const codexId = typeof pkg === 'string' ? pkg.trim() : '';
    if (!codexId) {
      codexDependencies = [];
      return;
    }
    try {
      const codexManifest = await fetchCodexManifest(CONFIG.file_registry_canister_id, codexId);
      const deps = codexManifest?.dependencies;
      codexDependencies = Array.isArray(deps)
        ? deps.map(String).filter(Boolean)
        : deps && typeof deps === 'object'
          ? Object.keys(deps)
          : [];
    } catch {
      codexDependencies = [];
    }
  }

  $: if (manifestRaw) {
    void loadCodexDependencies();
  }

  // The realm's own answer first: the registry may say "setup" long after the launch (realms-gos#921).
  $: inSetup = realmStage ? realmStage === 'setup' : isRealmInSetup(registryEntry);
  $: trackerProgress = deployment
    ? getDeploymentProgress(deployment, {
        deployTask: deployment.deployTask,
        codexDependencies,
        attemptMemory: jobId ? rememberJobAttempt(jobId, deployment) : null,
        attemptStartedAtMs: deployment.progress?.attemptStartedAtMs,
        inSetup,
      })
    : null;
  $: failureError = uniqueErrorText(deployment?.error || '');
  $: manifestPortalUrl = String(parseDeploymentManifest(manifestRaw)?.federation?.portal_url ?? '');
  $: visitUrl = deployment ? preferredVisitUrl(deployment, registryEntry, manifestPortalUrl) : null;
  $: setupUrl = inSetup && trackerProgress?.isComplete && !destroyProgress ? visitUrl : null;

  async function loadRegistryEntry(row) {
    if ((row?.raw_status || '').toLowerCase() !== 'completed' || !row.backend_canister_id) {
      registryEntry = null;
      return;
    }
    registryEntry = await fetchRegistryEntry(row.backend_canister_id);
  }

  async function loadManifest() {
    if (!jobId || !userPrincipal) return;
    manifestLoading = true;
    manifestError = null;
    try {
      manifestRaw = await fetchDeploymentManifest(jobId);
    } catch (err) {
      manifestRaw = null;
      manifestError = err?.message || 'Could not load manifest.';
    } finally {
      manifestLoading = false;
    }
  }

  $: jobId = ($page.url.searchParams.get('job') || '').trim();
  $: linkedDraft = deployment ? findDraftForDeployment(wizardDrafts, deployment) : null;
  $: editDraftHref = linkedDraft
    ? `${draftResumeUrl(linkedDraft, 6)}&edit=1`
    : '/deploy-gos';
  $: retryDeployHref = linkedDraft ? draftResumeUrl(linkedDraft, 6) : '/deploy-gos';
  $: destroyAllowed = canDestroyRealm(deployment, realmStage) && !destroyState;
  $: destroyProgress = destroyState
    ? getDestroyProgress({
        stageIndex: destroyState.stageIndex,
        isFailed: !!destroyState.error,
        error: destroyState.error,
        startedAt: destroyState.startedAt,
        isComplete: false,
        backendCanisterId: deployment?.backend_canister_id,
        frontendCanisterId: deployment?.frontend_canister_id,
      })
    : null;

  function formatDate(dateValue) {
    const n = Number(dateValue || 0);
    if (!Number.isFinite(n) || n <= 0) return '';
    const ms = n > 1e12 ? n : n * 1000;
    return new Date(ms).toLocaleString(undefined, {
      dateStyle: 'medium',
      timeStyle: 'short',
    });
  }

  async function refresh() {
    if (!jobId) {
      loadError = 'Missing deployment job id.';
      loading = false;
      return;
    }
    try {
      const row = await loadDeploymentRow(jobId);
      if (!row) {
        loadError = 'Deployment not found.';
        deployment = null;
        return;
      }
      if (userPrincipal && row.caller_principal && row.caller_principal !== userPrincipal.toText()) {
        loadError = 'This deployment belongs to another account.';
        deployment = null;
        return;
      }
      loadError = null;
      deployment = row;
      if ((row.raw_status || '').toLowerCase() === 'completed' && row.backend_canister_id) {
        const [stage, entry] = await Promise.all([
          fetchRealmStage(row.backend_canister_id),
          fetchRegistryEntry(row.backend_canister_id),
        ]);
        realmStage = stage;
        registryEntry = entry;
      } else {
        realmStage = null;
        registryEntry = null;
      }
    } catch (err) {
      console.error('Failed to load deployment:', err);
      loadError = err?.message || 'Failed to load deployment.';
    } finally {
      loading = false;
    }
  }

  onMount(async () => {
    if (!browser) return;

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
      goto('/');
      return;
    }

    userPrincipal = await getPrincipal();
    try {
      wizardDrafts = await listWizardDrafts();
    } catch (_) {
      wizardDrafts = [];
    }
    await refresh();
    await loadManifest();

    if (jobId && (deployment?.progress?.isActive || deployment?.raw_status === 'failed')) {
      stopPolling = startDeploymentJobPolling(jobId, async (row) => {
        deployment = row;
        if (!row.progress?.isActive) {
          try {
            wizardDrafts = await listWizardDrafts();
          } catch (_) { /* non-fatal */ }
          if (!manifestRaw && !manifestLoading) {
            await loadManifest();
          }
          if (!registryEntry) {
            await loadRegistryEntry(row);
          }
        }
      });
    }
  });

  onDestroy(() => {
    stopPolling();
  });

  async function removeFailedDeployment() {
    if (!jobId || !deployment || deleting) return;
    showDeleteConfirm = true;
  }

  async function confirmRemoveFailedDeployment() {
    if (!jobId || !deployment || deleting) return;
    deleting = true;
    deleteError = null;
    try {
      await deleteDeploymentJob(jobId);
      showDeleteConfirm = false;
      await goto('/my-dashboard?tab=realms');
    } catch (err) {
      console.error('Failed to delete deployment:', err);
      deleteError = err?.message || 'Failed to delete deployment.';
    } finally {
      deleting = false;
    }
  }

  function requestDestroyRealm() {
    if (!jobId || !deployment || destroying) return;
    showDestroyConfirm = true;
  }

  async function confirmDestroyRealm() {
    if (!jobId || !deployment || destroying) return;
    showDestroyConfirm = false;
    destroying = true;
    destroyError = null;
    destroyState = { stageIndex: 0, startedAt: Date.now() };
    try {
      await destroyRealmJob(jobId, {
        backendCanisterId: deployment.backend_canister_id || '',
        onProgress: (update) => {
          if (!destroyState) return;
          destroyState = {
            ...destroyState,
            stageIndex: update.stageIndex ?? destroyState.stageIndex,
          };
        },
      });
      if (userPrincipal) {
        saveDestroyRecord(
          userPrincipal.toText(),
          deploymentToDestroyRecord(deployment, Date.now()),
        );
      }
      await goto('/my-dashboard?tab=realms');
    } catch (err) {
      console.error('Failed to destroy realm:', err);
      destroyError = err?.message || 'Failed to destroy realm.';
      destroyState = {
        ...destroyState,
        error: destroyError,
      };
    } finally {
      destroying = false;
    }
  }
</script>

<svelte:head>
  <title>{deployment?.realm_name ? `${deployment.realm_name} — Deployment` : 'Deployment'} · Realms</title>
</svelte:head>

<div class="page">
  <header class="page-header">
    <a href="/my-dashboard?tab=realms" class="back-link">← My Dashboard</a>
    <h1>Deployment status</h1>
    {#if deployment?.realm_name}
      <p class="subtitle">{deployment.realm_name}</p>
    {/if}
  </header>

  {#if !jobId}
    <div class="card error-card">
      <p>No deployment job specified.</p>
      <a href="/my-dashboard?tab=realms" class="btn btn-outline">Back to My Realms</a>
    </div>
  {:else if loading}
    <div class="card loading-card">
      <div class="spinner"></div>
      <p>Loading deployment…</p>
    </div>
  {:else if loadError}
    <div class="card error-card">
      <p>{loadError}</p>
      <a href="/my-dashboard?tab=realms" class="btn btn-outline">Back to My Realms</a>
    </div>
  {:else if deployment}
    <div class="card">
      <div class="meta-row">
        <span class="meta-label">Job</span>
        <code class="job-id">{deployment.deployment_id}</code>
      </div>
      {#if deployment.created_at}
        <div class="meta-row">
          <span class="meta-label">Started</span>
          <span>{formatDate(deployment.created_at)}</span>
        </div>
      {/if}
      {#if deployment.progress?.finishedAtMs}
        <div class="meta-row">
          <span class="meta-label">Finished</span>
          <span>{formatDate(deployment.progress.finishedAtMs)}</span>
        </div>
      {/if}
      {#if deployment.progress?.isActive || liveTotalDurationLabel}
        <div class="meta-row">
          <span class="meta-label">Total duration</span>
          <span class="live-duration">
            {liveTotalDurationLabel || deployment.progress?.totalDurationLabel || '—'}
          </span>
        </div>
      {:else if deployment.progress?.totalDurationLabel}
        <div class="meta-row">
          <span class="meta-label">Total duration</span>
          <span>{deployment.progress.totalDurationLabel}</span>
        </div>
      {/if}
      {#if deployment.raw_status === 'completed' && deployment.backend_canister_id}
        <!-- Hidden until the subnet is read, and for good when it can't be: no empty row. -->
        <div class="meta-row" class:pending-row={!deploymentSubnet}>
          <span class="meta-label">Subnet</span>
          <RealmSubnet
            canisterId={deployment.backend_canister_id}
            showLabel={false}
            bind:subnetId={deploymentSubnet}
          />
        </div>
      {/if}
      {#if realmStage}
        <div class="meta-row">
          <span class="meta-label">Lifecycle stage</span>
          <span>{inSetup ? 'Setup' : stageLabel(realmStage)}</span>
        </div>
      {/if}
      {#if registryEntry && registryEntry.unlisted !== null}
        <!-- No row while the registry predates the flag: it cannot say, so neither do we. -->
        <div class="meta-row">
          <span class="meta-label">{$_('dashboard.listing_label')}</span>
          {#if registryEntry.unlisted}
            <span>
              {$_('dashboard.unlisted')} · <span class="listing-hint">{$_('dashboard.unlisted_hint')}</span>
            </span>
          {:else}
            <span>{$_('dashboard.listed')}</span>
          {/if}
        </div>
      {/if}

      <DeploymentProgress
        progress={destroyProgress || trackerProgress || deployment.progress}
        bind:liveTotalDurationLabel
        variant="full"
        showSteps={true}
      >
        {#if setupUrl}
          <a href={setupUrl} target="_blank" rel="noopener noreferrer" class="btn btn-primary setup-link">
            Continue setup →
          </a>
        {/if}
      </DeploymentProgress>

      <DeploymentManifestPanel
        manifestRaw={manifestRaw}
        frontendCanisterId={deployment.frontend_canister_id || ''}
        rawStatus={deployment.raw_status || deployment.status || ''}
        loading={manifestLoading}
        error={manifestError}
      />

      {#if isFailedDeployment(deployment)}
        <div class="failure-panel">
          <p class="failure-title">Deployment did not complete</p>
          {#if failureError && failureError !== trackerProgress?.currentDescription && failureError !== trackerProgress?.error}
            <p class="failure-error">{failureError}</p>
          {/if}
          <p class="failure-hint">
            Your wizard draft is available again. Edit your configuration or retry with the same settings.
          </p>
        </div>
      {/if}

      <div class="actions">
        {#if deployment.raw_status === 'completed' && visitUrl && !setupUrl}
          <a href={visitUrl} target="_blank" rel="noopener noreferrer" class="btn btn-primary">
            Visit Realm →
          </a>
        {/if}
        {#if isFailedDeployment(deployment)}
          <a href={editDraftHref} class="btn btn-primary">Edit configuration</a>
          <a href={retryDeployHref} class="btn btn-outline">Retry deployment</a>
          <button type="button" class="btn btn-danger" disabled={deleting} on:click={removeFailedDeployment}>
            {deleting ? 'Removing…' : 'Remove failed job'}
          </button>
        {/if}
        {#if destroyAllowed}
          <button type="button" class="btn btn-danger" on:click={requestDestroyRealm}>
            Destroy live realm
          </button>
        {/if}
        {#if deleteError}
          <p class="delete-error">{deleteError}</p>
        {/if}
        {#if destroyError}
          <p class="delete-error">{destroyError}</p>
        {/if}
        <a href="/my-dashboard?tab=realms" class="btn btn-outline">All deployments</a>
      </div>

      {#if deployment.progress?.isActive || deployment.raw_status === 'failed'}
        <p class="refresh-note">This page refreshes automatically every 5 seconds.</p>
      {/if}
    </div>
  {/if}

  <ConfirmModal
    open={showDeleteConfirm}
    title="Remove failed job?"
    message={deployment
      ? `Remove this failed deployment from your dashboard? The job record will be deleted; no live realm is affected. (${deployment.realm_name || deployment.deployment_id})`
      : 'Remove this failed deployment from your dashboard? The job record will be deleted; no live realm is affected.'}
    confirmLabel="Remove failed job"
    cancelLabel="Cancel"
    variant="danger"
    loading={deleting}
    on:cancel={() => { showDeleteConfirm = false; }}
    on:confirm={confirmRemoveFailedDeployment}
  />

  <ConfirmModal
    open={showDestroyConfirm}
    title="Destroy live realm?"
    message={deployment
      ? `Permanently destroy this alpha realm? It will be removed from the registry and its canisters deleted (cycles returned when possible). This cannot be undone. (${deployment.realm_name || deployment.deployment_id})`
      : 'Permanently destroy this alpha realm? It will be removed from the registry and its canisters deleted. This cannot be undone.'}
    confirmLabel="Destroy live realm"
    cancelLabel="Cancel"
    variant="danger"
    on:cancel={() => { showDestroyConfirm = false; }}
    on:confirm={confirmDestroyRealm}
  />
</div>

<style>
  .page {
    max-width: 720px;
    margin: 0 auto;
    padding: 2rem 1.5rem 4rem;
  }

  .page-header {
    margin-bottom: 1.5rem;
  }

  .back-link {
    display: inline-block;
    margin-bottom: 0.75rem;
    color: #525252;
    text-decoration: none;
    font-size: 0.875rem;
  }

  .back-link:hover {
    color: #171717;
    text-decoration: underline;
  }

  h1 {
    margin: 0;
    font-size: 1.75rem;
    font-weight: 700;
    color: #171717;
  }

  .subtitle {
    margin: 0.25rem 0 0;
    color: #525252;
    font-size: 1rem;
  }

  .card {
    background: #fff;
    border: 1px solid #e5e5e5;
    border-radius: 0.75rem;
    padding: 1.25rem;
    display: flex;
    flex-direction: column;
    gap: 1rem;
  }

  .meta-row {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    font-size: 0.875rem;
    color: #525252;
  }

  .listing-hint {
    color: #6b7280;
  }

  .pending-row {
    display: none;
  }

  .meta-label {
    font-weight: 600;
    color: #737373;
  }

  .job-id {
    font-size: 0.8125rem;
    word-break: break-all;
  }

  .live-duration {
    font-variant-numeric: tabular-nums;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-top: 0.25rem;
  }

  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 0.5rem 1rem;
    border-radius: 0.5rem;
    font-size: 0.875rem;
    font-weight: 600;
    text-decoration: none;
    border: 1px solid transparent;
  }

  .btn-primary {
    background: #171717;
    color: #fff;
  }

  .setup-link {
    align-self: flex-start;
    margin: 0.25rem 0;
  }

  .btn-outline {
    background: #fff;
    color: #171717;
    border-color: #d4d4d4;
  }

  .btn-danger {
    background: #fff;
    color: #b91c1c;
    border-color: #fecaca;
  }

  .btn-danger:hover:not(:disabled) {
    background: #fef2f2;
  }

  .delete-error {
    margin: 0;
    width: 100%;
    font-size: 0.8125rem;
    color: #b91c1c;
  }

  .refresh-note {
    margin: 0;
    font-size: 0.8125rem;
    color: #737373;
  }

  .failure-panel {
    padding: 0.75rem 1rem;
    border-radius: 0.5rem;
    background: #fef2f2;
    border: 1px solid #fecaca;
  }

  .failure-title {
    margin: 0 0 0.35rem;
    font-weight: 600;
    color: #991b1b;
  }

  .failure-error {
    margin: 0 0 0.35rem;
    font-size: 0.875rem;
    color: #7f1d1d;
    word-break: break-word;
  }

  .failure-hint {
    margin: 0;
    font-size: 0.8125rem;
    color: #7f1d1d;
  }

  .loading-card,
  .error-card {
    align-items: center;
    text-align: center;
  }

  .spinner {
    width: 2rem;
    height: 2rem;
    border: 3px solid #e5e5e5;
    border-top-color: #525252;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }

  @keyframes spin {
    to { transform: rotate(360deg); }
  }
</style>
