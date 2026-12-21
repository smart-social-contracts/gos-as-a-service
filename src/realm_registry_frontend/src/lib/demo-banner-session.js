/**
 * The demo banner (and the staging notice, under its own key) can be hidden, but only for the visit: the choice is
 * kept in `sessionStorage`, so it lasts until the tab is closed and the banner is back on the next visit (and once in
 * a new tab). It is never kept for good.
 * `storage` is a getter because reading `sessionStorage` itself throws where site data is blocked; the banner then
 * simply stays.
 */
export const HIDDEN_KEY = 'demo_data_banner_hidden';

/**
 * @param {() => Pick<Storage, 'getItem'>} storage
 * @param {string} [key] the notice's own key (the staging notice has one)
 */
export function readHiddenForSession(storage, key = HIDDEN_KEY) {
  try {
    return storage().getItem(key) === '1';
  } catch {
    return false;
  }
}

/**
 * @param {() => Pick<Storage, 'setItem'>} storage
 * @param {string} [key]
 */
export function hideForSession(storage, key = HIDDEN_KEY) {
  try {
    storage().setItem(key, '1');
  } catch {
    // Site data is blocked: the banner goes for this page view only.
  }
}
