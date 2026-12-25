/**
 * What the portal's environment decides on the page. The environment is `gos_environment` of `/canister_ids.js`, which
 * the conductor writes from the environment's sheet (casals*.json).
 */

/**
 * The environments that serve the demo's privacy and terms. demo.gos.earth is the demo portal, with simulated data.
 * Staging (staging.gos.earth) began as the demo's host and still serves the same texts, since anyone can sign in there.
 * Production never does.
 */
const DEMO_LEGAL_ENVIRONMENTS = new Set(['demo', 'staging']);

/** The bar at the top of every page, by environment: each of the two bars in its own environment only. */
const ENVIRONMENT_BARS = new Map([
  ['staging', 'staging'],
  ['demo', 'demo'],
  ['production', null],
  ['local', null],
  ['test', null]
]);

/** @param {string | undefined | null} gosEnvironment */
function normalized(gosEnvironment) {
  return (gosEnvironment || '').trim().toLowerCase();
}

/**
 * True where the privacy and terms pages are the demo's: the demo and staging portals.
 * @param {string | undefined | null} gosEnvironment the portal's `gos_environment` from /canister_ids.js
 */
export function isDemoEnvironment(gosEnvironment) {
  return DEMO_LEGAL_ENVIRONMENTS.has(normalized(gosEnvironment));
}

/**
 * Which bar the portal shows: "Staging: test environment" on staging, "Demo with simulated data" on the demo, none on
 * production, local and test. An environment that is missing or misspelled gets the `unknown` bar, so a staging or
 * demo portal that lost its name says that something is wrong instead of passing for production.
 *
 * @param {string | undefined | null} gosEnvironment the portal's `gos_environment` from /canister_ids.js
 * @param {string} [network] the portal's network: a local replica needs no name
 * @returns {'staging' | 'demo' | 'unknown' | null}
 */
export function environmentBar(gosEnvironment, network = '') {
  const environment = normalized(gosEnvironment) || (network === 'local' ? 'local' : '');
  const bar = ENVIRONMENT_BARS.get(environment);
  return /** @type {'staging' | 'demo' | 'unknown' | null} */ (bar === undefined ? 'unknown' : bar);
}
