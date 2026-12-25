/**
 * The top bar can be hidden, but only for the visit: the choice is kept in `sessionStorage`, so it lasts until the tab
 * is closed and the bar is back on the next visit (and in a new tab). It is never kept for good.
 * `storage` is a getter because reading `sessionStorage` itself throws where site data is blocked; the bar then simply
 * stays.
 */
export const HIDDEN_KEY = 'environment_bar_hidden';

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
    // Site data is blocked: the bar goes for this page view only.
  }
}
