import { ALPHA_INVITE_REQUEST_URL } from './invite-request-url.js';
import { LEGAL_CONTACT_EMAIL } from './legal/legal-info.js';

/** Whether the software is an alpha release: the Alpha bar's switch. Realms GOS has switches of the same name. */
export const ALPHA_RELEASE = true;

/**
 * The bars at the top of every page, each a word, a message and a few links: the Alpha bar on every environment during
 * the alpha release, and below it a second one that names staging or the demo.
 *
 * The environment is `gos_environment` of `/canister_ids.js`, which the conductor writes from the environment's sheet
 * (casals*.json). It alone picks the second bar. The Alpha message is the portal's own, or the one a registry controller set
 * with `set_alpha_message`, which needs no new portal build (realm_registry_backend/core/alpha_message.py).
 *
 * @typedef {'alpha' | 'staging' | 'demo' | 'unknown'} Bar
 */
/** The bar that names each environment. @type {Map<string, Bar[]>} */
const OWN_BARS = new Map([
  ['production', []],
  ['staging', ['staging']],
  ['demo', ['demo']]
]);

const PRIVACY = { text: 'environment_bar.privacy', href: '/privacy' };
const TERMS = { text: 'environment_bar.terms', href: '/terms' };

/** The links after the message, by bar. `text` is a locale key. @type {Record<Bar, { text: string, href: string }[]>} */
export const BAR_LINKS = {
  alpha: [
    { text: 'alpha_access.request', href: ALPHA_INVITE_REQUEST_URL },
    { text: 'hub.what_is_this', href: '/what-is-this/index.html' },
    PRIVACY,
    TERMS
  ],
  staging: [],
  demo: [
    PRIVACY,
    TERMS,
    { text: 'environment_bar.report', href: `mailto:${LEGAL_CONTACT_EMAIL}` }
  ],
  unknown: []
};

/**
 * Which bars the portal shows, from the top; none on a local or test platform. An environment that is missing or
 * misspelled gets the `unknown` bar, so a staging or demo portal that lost its name says so instead of passing for production.
 *
 * @param {string | undefined | null} gosEnvironment the portal's `gos_environment` from /canister_ids.js
 * @param {string} [network] the portal's network: a local replica needs no name
 * @param {boolean} [alphaRelease]
 * @returns {Bar[]}
 */
export function environmentBars(gosEnvironment, network = '', alphaRelease = ALPHA_RELEASE) {
  const environment = (gosEnvironment || '').trim().toLowerCase() || (network === 'local' ? 'local' : '');
  if (environment === 'local' || environment === 'test') return [];
  const own = OWN_BARS.get(environment) ?? ['unknown'];
  return alphaRelease ? ['alpha', ...own] : own;
}

/**
 * The controller's Alpha message in the visitor's language, else its English one, else the portal's own.
 *
 * @param {Record<string, string>} messages by language, as the registry's `get_runtime_flags` gives them
 * @param {string | null | undefined} language
 * @param {string} own
 */
export function alphaMessage(messages, language, own) {
  return messages[language || 'en'] || messages.en || own;
}
