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
 * Sends the browser to `address` if it may go there.
 * @param {unknown} address
 * @param {{ assign: (url: string) => void }} [location]
 * @returns {boolean} whether it went
 */
export function followRedirect(address, location = window.location) {
	if (!isFollowableRedirect(address)) return false;
	location.assign(/** @type {string} */ (address));
	return true;
}
