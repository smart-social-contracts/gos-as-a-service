/**
 * Which subnet a canister runs on, read live from the Internet Computer: a certified `read_state` of the canister's
 * `subnet` path (the same check the agent makes on every certificate), not the IC Dashboard API, which can lag.
 * The registry does not record a realm's subnet, and with "Automatic" placement nobody chose one, so this is the one
 * source that is always right. Answers are kept for the page's life: a canister moves subnet almost never.
 */

const CANISTER_ID = /^[a-z0-9]{5}(-[a-z0-9]{5}){3}-cai$/;

/** @type {Map<string, Promise<string>>} canister id → subnet id ('' when it could not be read) */
const cache = new Map();

/** @param {string} id */
export function looksLikeCanisterId(id) {
  return CANISTER_ID.test((id || '').trim());
}

async function defaultReadSubnet(canisterId) {
  const [{ HttpAgent, CanisterStatus }, { Principal }] = await Promise.all([
    import('@dfinity/agent'),
    import('@dfinity/principal'),
  ]);
  const host = window.location.hostname;
  const local = host.includes('localhost') || host.includes('127.0.0.1');
  const agent = await HttpAgent.create({ shouldFetchRootKey: local });
  const status = await CanisterStatus.request({
    canisterId: Principal.fromText(canisterId),
    agent,
    paths: ['subnet'],
  });
  return status.get('subnet')?.subnetId || '';
}

/**
 * The subnet id of a canister, or '' when the id is not a canister's or the read fails (offline, a local replica
 * without the path). Concurrent and repeated calls for one canister share one read.
 * @param {string} canisterId
 * @param {{ readSubnet?: (canisterId: string) => Promise<string> }} [options] `readSubnet` replaces the network read (tests)
 * @returns {Promise<string>}
 */
export function canisterSubnet(canisterId, { readSubnet = defaultReadSubnet } = {}) {
  const id = (canisterId || '').trim();
  const noBrowser = typeof window === 'undefined' && readSubnet === defaultReadSubnet;
  if (!looksLikeCanisterId(id) || noBrowser) {
    return Promise.resolve('');
  }
  const hit = cache.get(id);
  if (hit) return hit;
  const pending = Promise.resolve()
    .then(() => readSubnet(id))
    .then((subnetId) => String(subnetId || ''))
    .catch(() => '');
  cache.set(id, pending);
  // A failed read is not kept: the next card that asks tries again.
  pending.then((subnetId) => {
    if (!subnetId && cache.get(id) === pending) cache.delete(id);
  });
  return pending;
}

/** Forget every answer (tests). */
export function clearCanisterSubnetCache() {
  cache.clear();
}
