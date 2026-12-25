/**
 * The environments that serve the demo's privacy and terms. demo.gos.earth is the demo portal, with simulated data.
 * Staging (staging.gos.earth) began as the demo's host and still serves the same texts, since anyone can sign in there.
 * Production never does.
 */
const DEMO_LEGAL_ENVIRONMENTS = new Set(['demo', 'staging']);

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
