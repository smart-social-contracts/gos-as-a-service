/**
 * Opening the realm a portal page frames.
 *
 * The page covers the frame with its splash until the realm in it says it is ready (`ui:ready`, or a fallback some
 * seconds after the frame loads). The realm's brand, the logo on that splash, is read from its capital too, but the
 * splash must not wait for that read: a busy capital can take long to answer it. On the demo (21 Dec 2026) it took
 * 4 to 40 s and more, and the visitor sat on "Preparing realm…" while the realm behind it was ready.
 *
 * @param {string} slug
 * @param {{
 *   resolve: (slug: string) => Promise<any>,
 *   readInfo: (backendCanisterId: string) => Promise<{ logoUrl?: string } | null>,
 *   show: (data: any) => void,
 *   brand: (data: any, logoUrl: string) => void
 * }} steps `show` puts the realm in the frame at once; `brand` gets its logo (or '') whenever the capital answers.
 * @returns {Promise<any>} what `resolve` gave, once the realm is shown
 */
export async function openFramedRealm(slug, { resolve, readInfo, show, brand }) {
	const data = await resolve(slug);
	show(data);
	Promise.resolve()
		.then(() => readInfo(data.backend_canister_id))
		.then(
			(info) => brand(data, info?.logoUrl || ''),
			() => brand(data, '')
		);
	return data;
}
