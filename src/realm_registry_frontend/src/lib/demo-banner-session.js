/**
 * The demo banner can be hidden, but only for the visit: the choice is kept in `sessionStorage`, so it lasts until
 * the tab is closed and the banner is back on the next visit (and once in a new tab). It is never kept for good.
 * `storage` is a getter because reading `sessionStorage` itself throws where site data is blocked; the banner then
 * simply stays.
 */
export const HIDDEN_KEY = 'demo_data_banner_hidden';

/** @param {() => Pick<Storage, 'getItem'>} storage */
export function readHiddenForSession(storage) {
  try {
    return storage().getItem(HIDDEN_KEY) === '1';
  } catch {
    return false;
  }
}

/** @param {() => Pick<Storage, 'setItem'>} storage */
export function hideForSession(storage) {
  try {
    storage().setItem(HIDDEN_KEY, '1');
  } catch {
    // Site data is blocked: the banner goes for this page view only.
  }
}
