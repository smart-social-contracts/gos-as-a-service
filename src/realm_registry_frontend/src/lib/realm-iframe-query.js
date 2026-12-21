/**
 * The query of a realm's iframe in the portal (/r/<slug>/…).
 *
 * The portal's own parameters come first and are always its own: `portal`, `slug` and `shell` (a new `shell` makes
 * the browser drop a cached copy of the realm's document). After them comes the query of the address the visitor
 * arrived at, so that an invitation link (`/r/<slug>/join?quarter=<capital>&invite=<code>`) reaches the realm's join
 * page: without it the join page targets the least-full quarter, where an invitation of the capital is no code at all
 * (found on the demo, 6 Dec 2026).
 */
const PORTAL_PARAMS = ['portal', 'slug', 'shell'];

/**
 * @param {string} slug
 * @param {string} [arrivedSearch] the query of the address the visitor arrived at (`?quarter=…`), or ''
 * @returns {string} the iframe's query, without the leading `?`
 */
export function realmIframeQuery(slug, arrivedSearch = '') {
	const q = new URLSearchParams({ portal: '1', slug: slug || '', shell: '2' });
	for (const [key, value] of new URLSearchParams(arrivedSearch || '')) {
		if (!PORTAL_PARAMS.includes(key)) q.append(key, value);
	}
	return q.toString();
}
