/**
 * Hands the visitor's session to an embedded realm, as a delegation limited to
 * the realm's own canisters (see delegation-targets.js).
 *
 * A realm that asks with `staged: true` gets it at once for its capital and the
 * quarter it names, then again, wider, as more quarters are verified. Each one
 * replaces the last, and `payload.quarters` says which quarters it covers and
 * whether more will come. A realm built before that gets a single delegation,
 * once every quarter was asked: it would take a first, narrow one for the whole
 * and conclude that the visitor is a member of no quarter.
 *
 * Internet Identity's app delegations last five minutes (@icp-sdk/auth v11),
 * and the realm's extends the portal's, so it lapses with it. Each delivery
 * first refreshes the portal's own (`identity.refresh`, which mints only when
 * it is nearly spent) and remembers which one it extended (`deliveredFrom`):
 * the host re-delivers once the portal's own was replaced.
 *
 * @param {{
 *   getIdentity: () => Promise<any>,
 *   createVerifier: () => ReturnType<typeof import('./delegation-targets.js').createQuarterVerifier>,
 *   sign: (identity: any, targets: string[], sessionKeyDer: Uint8Array) => Promise<any>,
 *   post: (message: object) => void,
 *   onAuthState?: (needsLogin: boolean) => void,
 *   everyMs?: number,
 *   retryMs?: number
 * }} options `everyMs`: at most one wider delegation in this time.
 */
export function createSessionHandover({
	getIdentity,
	createVerifier,
	sign,
	post,
	onAuthState,
	everyMs = 400,
	retryMs = 400
}) {
	let verifier = null;
	/** Bumped on logout so a delegation in the making is not delivered afterwards. */
	let epoch = 0;
	/** The last request of the realm; the session key is the iframe's own. */
	let wanted = { sessionKeyDer: null, staged: false, quarter: '' };
	/** Deliveries run one after another: a narrower delegation must not land after a wider one. */
	let line = Promise.resolve();
	let wideningEpoch = -1;
	/** The portal's own delegation that the last one delivered extends. */
	let deliveredFrom = null;

	async function deliver(identity, from, at) {
		const { sessionKeyDer } = wanted;
		if (at !== epoch || !sessionKeyDer?.length) return;
		const quarters = from.progress();
		const targets = from.targets();
		// One retry: transient net::ERR_NETWORK_CHANGED / chunk-fetch blips
		// used to surface as a fatal "Login was cancelled" in the iframe.
		// A delegation with life left to extend: this replaces one that is nearly spent.
		await identity.refresh?.();
		if (at !== epoch) return;
		// Read in the same tick `sign` reads it, so it names the delegation the realm's extends.
		let base = identity.getDelegation?.();
		let scoped;
		try {
			scoped = await sign(identity, targets, sessionKeyDer);
		} catch {
			await new Promise((resolve) => setTimeout(resolve, retryMs));
			base = identity.getDelegation?.();
			scoped = await sign(identity, targets, sessionKeyDer);
		}
		if (at !== epoch) return;
		deliveredFrom = base;
		post({
			type: 'auth:delegation',
			payload: {
				delegation: scoped.delegationChain,
				backendCanisterId: targets[0],
				expiresAt: scoped.expiresAt,
				quarters
			}
		});
	}

	function enqueue(identity, from, at) {
		const turn = line.then(() => deliver(identity, from, at));
		line = turn.catch(() => {});
		return turn;
	}

	/** Verify the other quarters and deliver a wider delegation now and then, and one at the end. */
	async function widen(identity, from, at) {
		if (wideningEpoch === at) return;
		wideningEpoch = at;
		let last = Date.now();
		let covered = from.targets().length;
		try {
			await from.rest(() => {
				const reached = from.targets().length;
				if (reached === covered || Date.now() - last < everyMs) return;
				covered = reached;
				last = Date.now();
				enqueue(identity, from, at).catch(() => {});
			});
			await enqueue(identity, from, at);
		} catch (e) {
			console.error('[portal-bridge] could not widen the delegation:', e);
		} finally {
			if (wideningEpoch === at) wideningEpoch = -1;
		}
	}

	async function send(interactive = false) {
		const at = epoch;
		try {
			const { sessionKeyDer, staged, quarter } = wanted;
			if (!sessionKeyDer?.length) return;
			const identity = await getIdentity();
			if (at !== epoch) return;
			if (!identity) {
				// No session. A Sign in click navigates via auth:open-login;
				// a probe just waits. Neither one covers the realm with a card.
				if (interactive) onAuthState?.(true);
				post({
					type: 'auth:pending',
					error: 'Portal session required — complete sign-in on the portal'
				});
				return;
			}
			// The quarters are read afresh on each request, so one created
			// mid-session is covered on renewal.
			verifier ??= createVerifier();
			const own = verifier;
			await own.first(quarter);
			if (!staged) await own.rest();
			await enqueue(identity, own, at);
			if (at !== epoch) return;
			onAuthState?.(false);
			if (staged) void widen(identity, own, at);
		} catch (e) {
			console.error('[portal-bridge] delegation failed:', e);
			if (at === epoch) post({ type: 'auth:error', error: String(e?.message || e) });
		}
	}

	function forget() {
		epoch += 1;
		verifier?.stop();
		verifier = null;
		wanted = { sessionKeyDer: null, staged: false, quarter: '' };
		deliveredFrom = null;
	}

	return {
		/** The realm asks for the session (`auth:request-delegation`). */
		request(payload) {
			wanted = {
				sessionKeyDer: payload?.sessionPublicKeyDer?.length ? new Uint8Array(payload.sessionPublicKeyDer) : null,
				staged: payload?.staged === true,
				quarter: typeof payload?.quarter === 'string' ? payload.quarter : ''
			};
			return send(payload?.interactive === true);
		},
		/** Answer the last request again, e.g. after the visitor signed in. */
		resend: () => send(false),
		/** Whether the realm has asked for the session (and the visitor has not signed out since). */
		wanted: () => Boolean(wanted.sessionKeyDer?.length),
		/** The portal's own delegation that the last one delivered extends (null before the first). */
		deliveredFrom: () => deliveredFrom,
		/** The visitor signed out, or the embed is gone. */
		forget
	};
}
