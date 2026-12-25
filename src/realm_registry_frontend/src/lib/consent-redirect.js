/**
 * Where the MCP consent page may send the member once they answered: the client's own redirect address, which
 * the server hands back as `redirect_to`. The page follows it only when it is a web page (https, with a host) or
 * a native app's listener on the member's own machine (http on 127.0.0.1, [::1] or localhost), with no user name,
 * password or fragment. ggg-mcp registers clients by the same rule (`redirect_problem` in ggg_mcp/oauth.py).
 */

const LOOPBACK_HOSTS = new Set(['127.0.0.1', '[::1]', 'localhost']);

/**
 * @param {unknown} address
 * @returns {boolean}
 */
export function isFollowableRedirect(address) {
	if (typeof address !== 'string' || address.includes('#')) return false;
	let url;
	try {
		url = new URL(address);
	} catch {
		return false;
	}
	if (url.username || url.password) return false;
	if (url.protocol === 'https:') return url.hostname !== '';
	return url.protocol === 'http:' && LOOPBACK_HOSTS.has(url.hostname);
}

/**
 * Whether `address` goes to the host the consent page showed the member (`redirect_uri_host`): its host, with or
 * without the port, compared without case. True when the page showed none.
 * @param {string} address
 * @param {unknown} shownHost
 */
export function goesToShownHost(address, shownHost) {
	if (typeof shownHost !== 'string' || !shownHost.trim()) return true;
	const want = shownHost.trim().toLowerCase();
	try {
		const url = new URL(address);
		return url.host.toLowerCase() === want || url.hostname.toLowerCase() === want;
	} catch {
		return false;
	}
}

/**
 * Sends the browser to `address` if it may go there, and only to the host the page showed when it showed one.
 * @param {unknown} address
 * @param {{ assign: (url: string) => void }} [location]
 * @param {unknown} [shownHost] the host the page showed as where approval returns to
 * @returns {boolean} whether it went
 */
export function followRedirect(address, location = window.location, shownHost = '') {
	if (!isFollowableRedirect(address)) return false;
	if (!goesToShownHost(/** @type {string} */ (address), shownHost)) return false;
	location.assign(/** @type {string} */ (address));
	return true;
}
