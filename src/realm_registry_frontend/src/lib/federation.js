import { CONFIG } from '$lib/config.js';
import { realmIframeQuery } from '$lib/realm-iframe-query.js';
import { isCanisterId } from '$lib/realm-paths.js';

/**
 * IC asset canister origin for a realm frontend.
 * @param {string} frontendCanisterId
 * @param {string} [network]
 * @param {{ portalIframe?: boolean }} [opts]
 *   Portal embeds use `{id}.raw.icp0.io` so the IC service worker does not
 *   run response verification in a third-party iframe (which yields HTTP 503).
 */
export function realmFrontendOrigin(
	frontendCanisterId,
	network = CONFIG.deploy_queue_network,
	{ portalIframe = false } = {},
) {
	const id = (frontendCanisterId || '').trim();
	// A frontend is a canister: a row with any other text is not framed and gets no session.
	if (!isCanisterId(id)) return '';
	if (typeof window !== 'undefined') {
		const host = window.location.hostname;
		if (host.includes('localhost') || host.includes('127.0.0.1')) {
			const port = window.location.port || '4943';
			return `http://${id}.localhost:${port}`;
		}
	}
	if (network === 'local') {
		return `http://${id}.localhost:4943`;
	}
	if (portalIframe) {
		return `https://${id}.raw.icp0.io`;
	}
	return `https://${id}.icp0.io`;
}

/**
 * Map internal extension bundle paths to user-facing realm routes for iframe src.
 * Bad portal history entries may contain `/ext/{id}/…/index.html`; the realm
 * frontend serves those only as static assets, not as SPA routes.
 */
export function normalizeRealmIframePath(subPath = '') {
	const p = subPath.startsWith('/') ? subPath : subPath ? `/${subPath}` : '';
	const extMatch = p.match(/^\/ext\/([^/]+)(?:\/.*)?$/);
	if (extMatch) return `/extensions/${extMatch[1]}`;
	return p || '/';
}

/**
 * The origin the portal puts a realm's frame at, from the frontend canister the registry records for it. The
 * portal hands its session over to this origin only (portal-bridge-host.js).
 * @param {string} frontendCanisterId
 * @returns {string} '' when there is no such origin
 */
export function realmFrameOrigin(frontendCanisterId) {
	const base = realmFrontendOrigin(frontendCanisterId, CONFIG.deploy_queue_network, {
		portalIframe: true,
	});
	try {
		return base ? new URL(base).origin : '';
	} catch {
		return '';
	}
}

export function realmIframeUrl(frontendCanisterId, slug, subPath = '', arrivedSearch = '') {
	const base = realmFrameOrigin(frontendCanisterId);
	if (!base) return '';
	const path = normalizeRealmIframePath(subPath);
	// `shell` changes the iframe URL when the realm shell is replaced, so the
	// browser does not keep a cached copy of the previous document.
	return `${base}${path}?${realmIframeQuery(slug, arrivedSearch)}`;
}

export function portalPath(slug, subPath = '') {
	const p = subPath.startsWith('/') ? subPath : subPath ? `/${subPath}` : '';
	return `/r/${encodeURIComponent(slug)}${p}`;
}
