/**
 * Paths and ids a realm in the portal's frame gives the portal, checked before the portal acts on them.
 * Pure: no $lib imports, so node:test loads it directly.
 */

const BASE = 'https://portal.invalid';

/**
 * The portal path of `subPath` inside the realm `slug`, resolved as the browser resolves it (`..`, `.`, backslashes):
 * the result is under /r/<slug>/, else it is the realm's own root.
 * @param {string} slug
 * @param {unknown} subPath
 * @returns {string} path, search and hash
 */
export function realmSubPath(slug, subPath) {
	const root = `/r/${encodeURIComponent(slug)}`;
	if (typeof subPath !== 'string' || !subPath) return root;
	const p = subPath.startsWith('/') ? subPath : `/${subPath}`;
	let url;
	try {
		url = new URL(root + p, BASE);
	} catch {
		return root;
	}
	if (url.origin !== BASE) return root;
	if (url.pathname !== root && !url.pathname.startsWith(`${root}/`)) return root;
	return url.pathname + url.search + url.hash;
}

/**
 * Where to go back to after signing in: `returnTo` resolved against `origin`, when it stays on that origin; else '/'.
 * @param {unknown} returnTo
 * @param {string} origin
 * @returns {string}
 */
export function sameOriginReturn(returnTo, origin) {
	if (typeof returnTo !== 'string' || !returnTo) return '/';
	try {
		const own = new URL(origin).origin;
		const url = new URL(returnTo.startsWith('/') ? returnTo : `/${returnTo}`, own);
		if (url.origin !== own) return '/';
		const path = url.pathname + url.search + url.hash;
		// Dot segments can leave a path that starts with '//', which a browser reads as another host: resolved once
		// more, it must still be the portal's.
		return !path.startsWith('//') && new URL(path, own).origin === own ? path : '/';
	} catch {
		return '/';
	}
}

const B32 = 'abcdefghijklmnopqrstuvwxyz234567';
const CRC_TABLE = (() => {
	const t = new Uint32Array(256);
	for (let n = 0; n < 256; n++) {
		let c = n;
		for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
		t[n] = c >>> 0;
	}
	return t;
})();

function crc32(bytes) {
	let c = 0xffffffff;
	for (const b of bytes) c = CRC_TABLE[(c ^ b) & 0xff] ^ (c >>> 8);
	return (c ^ 0xffffffff) >>> 0;
}

/**
 * A canister id: principal text (base32 groups of five whose first four bytes are the CRC32 of the rest) naming a
 * canister, not a person's or a service's key (those end in 0x02) nor the anonymous principal.
 * @param {unknown} value
 * @returns {boolean}
 */
export function isCanisterId(value) {
	if (typeof value !== 'string') return false;
	const parts = value.split('-');
	if (parts.length < 2 || parts.slice(0, -1).some((p) => p.length !== 5)) return false;
	const last = parts[parts.length - 1];
	if (last.length < 1 || last.length > 5) return false;
	let bits = 0;
	let n = 0;
	const out = [];
	for (const ch of parts.join('')) {
		const v = B32.indexOf(ch);
		if (v < 0) return false;
		bits = (bits << 5) | v;
		n += 5;
		if (n >= 8) {
			n -= 8;
			out.push((bits >>> n) & 0xff);
		}
	}
	if (out.length < 5 || out.length > 33) return false;
	const body = Uint8Array.from(out.slice(4));
	const sum = ((out[0] << 24) | (out[1] << 16) | (out[2] << 8) | out[3]) >>> 0;
	if (crc32(body) !== sum) return false;
	// Only the canonical text: the padding bits of the last character are part of it.
	if (principalText(Uint8Array.from(out)) !== value) return false;
	return body[body.length - 1] === 0x01;
}

/** Bytes (checksum first) in principal text: base32, groups of five. */
function principalText(bytes) {
	let out = '';
	let bits = 0;
	let value = 0;
	for (const b of bytes) {
		value = (value << 8) | b;
		bits += 8;
		while (bits >= 5) {
			out += B32[(value >>> (bits - 5)) & 31];
			bits -= 5;
		}
	}
	if (bits > 0) out += B32[(value << (5 - bits)) & 31];
	return out.match(/.{1,5}/g)?.join('-') ?? '';
}
