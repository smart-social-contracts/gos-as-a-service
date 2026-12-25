/**
 * Each top bar can be hidden, but only for the visit: the choice is kept in `sessionStorage`, so it lasts until the tab
 * is closed and the bar is back on the next visit (and in a new tab). It is never kept for good.
 * `storage` is a getter because reading `sessionStorage` itself throws where site data is blocked; the bar then simply
 * stays.
 */
export const hiddenKey = (bar) => `environment_bar_hidden:${bar}`;

/** @param {() => Pick<Storage, 'getItem'>} storage @param {string} bar */
export function readHiddenForSession(storage, bar) {
  try {
    return storage().getItem(hiddenKey(bar)) === '1';
  } catch {
    return false;
  }
}

/** @param {() => Pick<Storage, 'setItem'>} storage @param {string} bar */
export function hideForSession(storage, bar) {
  try {
    storage().setItem(hiddenKey(bar), '1');
  } catch {
    // Site data is blocked: the bar goes for this page view only.
  }
}
