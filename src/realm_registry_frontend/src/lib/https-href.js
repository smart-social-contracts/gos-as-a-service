/**
 * The href for a link to elsewhere that the portal shows but did not write (an assistant's answer, a release's notes),
 * or null when it is not an `https:` address. Relative and other schemes (`javascript:`, `data:`, `http:` …) are
 * refused: the caller then shows the words alone.
 * @param {unknown} target
 * @returns {string | null}
 */
export function httpsHref(target) {
  if (typeof target !== 'string') return null;
  try {
    const url = new URL(target);
    return url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}
