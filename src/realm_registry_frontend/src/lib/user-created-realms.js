/**
 * Resolve realms created by a user on the registry canister.
 *
 * Registry realm IDs are backend canister IDs (set during deploy registration),
 * not the user's Internet Identity principal.
 */

import { httpsHref } from './https-href.js';
import { isCanisterId } from './realm-paths.js';

/**
 * An address the portal links a visitor to: https, or http on localhost while the portal itself runs on localhost
 * (a local network). Anything else is no link: null.
 * @param {unknown} url
 * @returns {string | null}
 */
export function visitHref(url) {
  if (typeof url !== 'string' || !url.trim()) return null;
  if (httpsHref(url.trim())) return url.trim();
  const local = (h) => h === 'localhost' || h.endsWith('.localhost') || h === '127.0.0.1';
  try {
    const u = new URL(url.trim());
    const here = typeof window !== 'undefined' ? window.location.hostname : '';
    return u.protocol === 'http:' && local(u.hostname) && local(here) ? url.trim() : null;
  } catch {
    return null;
  }
}

function realmVisitUrl(record) {
  const url = (record.url || record.backend_url || '').trim();
  if (url) return visitHref(url.replace(/\/+$/, '') + '/') ?? '';
  const fe = (record.frontend_canister_id || '').trim();
  if (isCanisterId(fe)) return `https://${fe}.icp0.io/`;
  return '';
}

/** A registry RealmRecord as the dashboard keeps it. */
export function recordToRow(record) {
  return {
    id: record.id,
    name: record.name || record.id,
    url: realmVisitUrl(record),
    frontend_canister_id: record.frontend_canister_id || '',
    listing_status: record.listing_status || 'live',
    unlisted: unlistedFromRecord(record),
  };
}

/**
 * Whether the registry keeps the realm off the directory and the globe: true or false, or null when the registry
 * does not say. `unlisted` is Candid `opt bool`: `[true]`/`[false]`, or `[]` from a registry that predates the field.
 */
export function unlistedFromRecord(record) {
  const value = record?.unlisted;
  return Array.isArray(value) && typeof value[0] === 'boolean' ? value[0] : null;
}

/** Registry listing status: "setup" | "live" (absent ⇒ live). */
export function effectiveListingStatus(registryEntry) {
  const status = (registryEntry?.listing_status || '').trim().toLowerCase();
  return status === 'setup' ? 'setup' : 'live';
}

export function isRealmInSetup(registryEntry) {
  return effectiveListingStatus(registryEntry) === 'setup';
}

/** Collect backend canister IDs from completed deployment jobs owned by the user. */
export function backendIdsFromDeployments(deployments, principalText) {
  const ids = new Set();
  for (const d of deployments || []) {
    if ((d.caller_principal || '') !== principalText) continue;
    if ((d.raw_status || d.status || '').toLowerCase() !== 'completed') continue;
    const backendId = (d.backend_canister_id || '').trim();
    if (backendId) ids.add(backendId);
  }
  return ids;
}

/**
 * @param {string} principalText
 * @param {object[]} [deployments] - optional preloaded deployment rows
 * @param {object[]} [previous] - the last answer: a realm that cannot be read now keeps its row from it
 * @returns {Promise<object[]>}
 */
export async function fetchCreatedRealmsForUser(principalText, deployments = null, previous = []) {
  if (!principalText) return [];

  const { backend } = await import('$lib/canisters.js');
  const realmIds = new Set();

  // Legacy installs used the caller principal as realm id.
  realmIds.add(principalText);

  let rows = deployments;
  if (rows == null) {
    const { fetchDeploymentJobsFromInstaller } = await import('$lib/installer-queue.js');
    const jobs = await fetchDeploymentJobsFromInstaller();
    rows = jobs.filter((j) => (j.caller_principal || '') === principalText);
  }

  for (const id of backendIdsFromDeployments(rows, principalText)) {
    realmIds.add(id);
  }

  const found = new Map();
  await Promise.all([...realmIds].map(async (realmId) => {
    try {
      const result = await backend.get_realm(realmId);
      if (result?.Ok) {
        const row = recordToRow(result.Ok);
        found.set(row.id, row);
      }
    } catch {
      const row = previous.find((realm) => realm.id === realmId);
      if (row) found.set(realmId, row);
    }
  }));

  return [...found.values()].sort((a, b) =>
    (a.name || '').localeCompare(b.name || '', undefined, { sensitivity: 'base' }),
  );
}

/** @returns {Map<string, object>} backend canister id → registry row */
export function indexCreatedRealmsByBackend(realms) {
  const map = new Map();
  for (const realm of realms || []) {
    const id = (realm.id || '').trim();
    if (id) map.set(id, realm);
  }
  return map;
}

/** Registry row for a deployment job, if the realm is listed on-chain. */
export function registryEntryForDeployment(deployment, registryByBackend) {
  const backend = (deployment?.backend_canister_id || '').trim();
  if (!backend || !registryByBackend) return null;
  return registryByBackend.get(backend) || null;
}

/** True for the backend canister's own address, which a registry row without a portal URL falls back to. */
function isBackendCanisterUrl(url, backendId) {
  const id = (backendId || '').trim().toLowerCase();
  if (!id) return false;
  const host = url.trim().toLowerCase().replace(/^https?:\/\//, '').replace(/\/+$/, '');
  return host === `${id}.icp0.io` || host === `${id}.ic0.app`;
}

/**
 * Where "Visit Realm" goes: the realm's portal URL (`<portal>/r/<slug>`), as the registry
 * records it, else as the deployment manifest asked for it; the job's raw `<frontend>.icp0.io`
 * link only when neither is known.
 *
 * @param {object|null} deployment
 * @param {object|null} registryEntry - registry row for the realm, if listed
 * @param {string} [manifestPortalUrl] - `federation.portal_url` from the deployment manifest
 */
export function preferredVisitUrl(deployment, registryEntry, manifestPortalUrl = '') {
  // Each candidate is linked only as an https address (visitHref); one that is not is skipped.
  const fromRegistry = (registryEntry?.url || '').trim();
  if (fromRegistry && !isBackendCanisterUrl(fromRegistry, registryEntry?.id || deployment?.backend_canister_id)) {
    const href = visitHref(fromRegistry.replace(/\/+$/, '') + '/');
    if (href) return href;
  }
  const fromManifest = String(manifestPortalUrl ?? '').trim();
  if (fromManifest) {
    const href = visitHref(fromManifest.replace(/\/+$/, '') + '/');
    if (href) return href;
  }
  return visitHref((deployment?.realm_url || '').trim());
}

/**
 * The registry's row for one realm, by its backend canister id; null when the
 * registry does not list it (yet) or cannot be reached.
 *
 * @param {string} backendId
 * @returns {Promise<object|null>}
 */
export async function fetchRegistryEntry(backendId) {
  const id = (backendId || '').trim();
  if (!id) return null;
  try {
    const { backend } = await import('$lib/canisters.js');
    const result = await backend.get_realm(id);
    return result?.Ok ? recordToRow(result.Ok) : null;
  } catch {
    return null;
  }
}
