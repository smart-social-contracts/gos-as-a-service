/**
 * The personal AI agent the registry panel can connect via the existing
 * Geister MCP connector: any MCP client, named by no product (the user, 3 Dec 2026:
 * "Instead of referring to specific models ... we should just mention 'AI agent'").
 */
export const PERSONAL_PROVIDER_IDS = Object.freeze(['agent']);

/** Ids saved before there was one generic agent: ChatGPT, Claude and Grok had a button each. */
const LEGACY_PROVIDER_IDS = Object.freeze(['chatgpt', 'claude', 'grok']);

/** @typedef {'agent'} PersonalProviderId */

/**
 * @typedef {{
 *   id: PersonalProviderId,
 *   label: string,
 *   stepDefaults: [string, string, string],
 * }} PersonalProvider
 */

/** @type {readonly PersonalProvider[]} */
export const PERSONAL_PROVIDERS = Object.freeze([
  {
    id: 'agent',
    label: 'AI agent',
    stepDefaults: [
      'In your AI agent: Settings → Connectors → add a custom MCP connector.',
      'Paste the Realms MCP URL and continue.',
      'Sign in with Internet Identity and choose read-only or full access.',
    ],
  },
]);

/** @param {unknown} id */
export function isPersonalProviderId(id) {
  return typeof id === 'string' && PERSONAL_PROVIDER_IDS.includes(id);
}

/** @param {unknown} id */
export function getPersonalProvider(id) {
  if (!isPersonalProviderId(id)) return null;
  return PERSONAL_PROVIDERS.find((p) => p.id === id) || null;
}

/** @param {unknown} raw */
export function normalizeConnectedProviders(raw) {
  if (!Array.isArray(raw)) return [];
  const seen = new Set();
  /** @type {PersonalProviderId[]} */
  const out = [];
  for (const raw_id of raw) {
    const id = LEGACY_PROVIDER_IDS.includes(raw_id) ? 'agent' : raw_id;
    if (!isPersonalProviderId(id) || seen.has(id)) continue;
    seen.add(id);
    out.push(id);
  }
  return out;
}

/**
 * First-open / unconnected: offer to connect an AI agent until the user
 * connects one or dismisses the suggestion. Built-in chat is unrelated.
 *
 * @param {{ connectedProviders?: unknown, dismissConnectSuggestion?: unknown }} prefs
 */
export function shouldOfferPersonalConnect(prefs = {}) {
  if (prefs.dismissConnectSuggestion === true) return false;
  return normalizeConnectedProviders(prefs.connectedProviders).length === 0;
}

/** @param {unknown} label */
export function providerLabelMentionsCloud(label) {
  return typeof label === 'string' && /\bcloud\b/i.test(label);
}
