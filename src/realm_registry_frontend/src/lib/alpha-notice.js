/**
 * The words of the Alpha box. The portal has its own (`alpha_access` in the locales); a registry controller may put
 * others in their place with `set_alpha_notice`, which needs no new portal build
 * (realm_registry_backend/core/alpha_notice.py).
 *
 * @typedef {Record<string, { what?: string, title?: string, body?: string }>} AlphaNotice words by language
 */

/** The value that stood for "dismissed" before the words could change: it still means the portal's own words. */
const OWN_WORDS = 'true';

/**
 * `alpha_notice` of the registry's `get_runtime_flags`: `false` for no box, else the controller's words. Anything
 * else (a registry without the setting) means the portal's own words.
 *
 * @param {unknown} value
 * @returns {AlphaNotice | false}
 */
export function readAlphaNotice(value) {
  if (value === false) return false;
  return value && typeof value === 'object' && !Array.isArray(value) ? /** @type {AlphaNotice} */ (value) : {};
}

/**
 * One text of the box: the controller's in the visitor's language, else the controller's in English, else the
 * portal's own. English comes before the portal's own so that no language keeps words the controller replaced.
 *
 * @param {AlphaNotice | false} notice
 * @param {'what' | 'title' | 'body'} field
 * @param {string | null | undefined} language
 * @param {string} own the portal's own text
 */
export function alphaNoticeText(notice, field, language, own) {
  if (!notice) return own;
  return notice[language || 'en']?.[field] || notice.en?.[field] || own;
}

/**
 * What to remember when a visitor closes the box: these words, so that the box is back once a controller changes them.
 *
 * @param {AlphaNotice | false} notice
 */
export function alphaNoticeDismissal(notice) {
  return notice && Object.keys(notice).length ? JSON.stringify(notice) : OWN_WORDS;
}
