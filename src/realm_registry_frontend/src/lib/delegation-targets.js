/**
 * Which canisters the portal lets an embedded realm act on as the visitor.
 *
 * The backend comes from the registry. Quarters come from the realm itself,
 * which a hijacked or self-registered realm could use to name the registry, the
 * installer or another realm and receive the visitor's delegation there. So a
 * quarter is accepted only when the canister itself says its capital is this
 * realm's backend: a realm can then only widen the delegation to canisters that
 * claim to be its own quarters, which harms nobody else. Another realm's
 * backend is a capital or independent realm and reports no capital.
 *
 * Asking a quarter costs about 0.1 s of signature checks, so a city of 85
 * quarters takes seconds. The verifier therefore answers in two steps: `first`
 * is the capital, the quarters this browser verified lately and the one the
 * visitor needs now; `rest` goes through the others, a few at a time.
 */
import { createCapitalAskers } from './capital-askers.js';
import { fetchFederationCapital, fetchJoinTargets } from './realm-gos-client.js';

const REQUEST_TIMEOUT_MS = 5000;
// A federation has at most this many quarters (realms-gos MAX_QUARTERS); a hijacked realm could
// report millions to make the portal query them all.
const MAX_QUARTERS = 500;
const CONCURRENCY = 8;
/** A quarter that did not confirm is asked once more: one lost reply must not lock its members out. */
const TRIES = 2;
/** How long a verified quarter is not asked again. It can leave its realm meanwhile, so not for long. */
export const VERIFIED_FOR_MS = 24 * 60 * 60 * 1000;

function withTimeout(promise, timeoutMs) {
	let timer;
	const timeout = new Promise((_, reject) => {
		timer = setTimeout(() => reject(new Error(`no answer in ${timeoutMs} ms`)), timeoutMs);
	});
	return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

/**
 * The quarters of one realm this browser verified, with the time it did. Only the portal's own
 * origin can write it, never the embedded realm. It says nothing about the visitor.
 */
export function verifiedMemory(backendCanisterId, { storage = globalThis.localStorage, now = Date.now } = {}) {
	const key = `portal:verified-quarters:${backendCanisterId}`;
	const read = () => {
		try {
			const saved = JSON.parse(storage.getItem(key) || '{}');
			const at = now();
			return Object.fromEntries(
				Object.entries(saved).filter(([, time]) => time <= at && at - time < VERIFIED_FOR_MS)
			);
		} catch {
			return {};
		}
	};
	return {
		ids: () => Object.keys(read()),
		add(id) {
			try {
				storage.setItem(key, JSON.stringify({ ...read(), [id]: now() }));
			} catch {
				// storage unavailable or full: the quarter is verified again next time
			}
		}
	};
}

/**
 * @param {string} backendCanisterId the realm's capital backend, as the registry recorded it
 * @param {string[]} platformCanisterIds registry, installer, file registry, ...
 *   Refused even when named, because a slug claim can record any ID as the realm.
 * @param {{ fetchQuarterIds?: Function, fetchCapital?: Function, askers?: { ask: Function, close: Function },
 *   timeoutMs?: number, memory?: { ids: () => string[], add: (id: string) => void } }} [options]
 *   `fetchCapital` asks one quarter now; `askers` go through the rest off the main thread.
 */
export function createQuarterVerifier(
	backendCanisterId,
	platformCanisterIds,
	{
		fetchQuarterIds = fetchJoinTargets,
		fetchCapital = fetchFederationCapital,
		askers = createCapitalAskers(fetchCapital),
		timeoutMs = REQUEST_TIMEOUT_MS,
		memory = verifiedMemory(backendCanisterId)
	} = {}
) {
	if (platformCanisterIds.includes(backendCanisterId)) {
		throw new Error(`Refusing to delegate to platform canister ${backendCanisterId}`);
	}
	/** The quarters the realm reports, without the platform's canisters. */
	let candidates = [];
	const verified = new Set();
	const asking = new Set();
	const tries = new Map();
	let listing = null;
	let sweep = null;
	let stopped = false;

	function list() {
		listing ??= (async () => {
			let reported = [];
			try {
				reported = await withTimeout(fetchQuarterIds(backendCanisterId), timeoutMs);
			} catch (err) {
				console.warn('[delegation] could not read the realm quarters', err);
			}
			const named = [];
			for (const id of new Set(reported)) {
				if (id === backendCanisterId) continue;
				if (platformCanisterIds.includes(id)) {
					console.warn(`[delegation] not delegating to ${id}: it is a platform canister`);
				} else {
					named.push(id);
				}
			}
			if (named.length > MAX_QUARTERS) {
				console.warn(`[delegation] the realm reports ${named.length} quarters, checking the first ${MAX_QUARTERS}`);
				named.length = MAX_QUARTERS;
			}
			// A failed read is an empty list: keep the quarters known before it.
			if (named.length) candidates = named;
			for (const id of memory.ids()) if (candidates.includes(id)) verified.add(id);
		})().finally(() => {
			listing = null;
		});
		return listing;
	}

	/** Ask one canister for its capital, and take it when that is this realm. */
	async function verify(id, ask) {
		try {
			const capital = await withTimeout(ask(id), timeoutMs);
			if (capital === backendCanisterId) {
				verified.add(id);
				memory.add(id);
			} else if (!verified.has(id)) {
				console.warn(`[delegation] not delegating to ${id}: its capital is '${capital}'`);
			}
		} catch (err) {
			if (!verified.has(id)) console.warn(`[delegation] not delegating to ${id}: could not verify it`, err);
		}
	}

	/**
	 * The quarter the visitor waits for. It has a question of its own, on this thread: the sweep may be asking it
	 * already, behind the others in the workers. Asked once more at once when it does not confirm.
	 */
	async function verifyNow(id) {
		for (let n = 0; n < TRIES && !verified.has(id); n++) await verify(id, fetchCapital);
	}

	/** One question of the sweep. */
	async function check(id) {
		if (verified.has(id)) return;
		tries.set(id, (tries.get(id) || 0) + 1);
		asking.add(id);
		await verify(id, askers.ask);
		asking.delete(id);
	}

	const settled = (id) => verified.has(id) || (tries.get(id) || 0) >= TRIES;

	/** The backend first, then the quarters verified so far. */
	const targets = () => [backendCanisterId, ...candidates.filter((id) => verified.has(id))];

	const progress = () => ({
		ready: targets().slice(1),
		checked: candidates.filter((id) => settled(id) && !asking.has(id)).length,
		total: candidates.length,
		done: !sweep && candidates.every(settled)
	});

	return {
		targets,
		progress,

		/** Read the realm's quarters and verify `quarterId`, the one the visitor needs now. */
		async first(quarterId = '') {
			const wanted = quarterId && quarterId !== backendCanisterId && !platformCanisterIds.includes(quarterId);
			const listed = list();
			// A quarter the realm has named before need not wait for the list to be read again.
			await Promise.all([wanted && candidates.includes(quarterId) ? null : listed, wanted ? verifyNow(quarterId) : null]);
			return targets();
		},

		/** Verify every other quarter. `onStep` runs after each answer. */
		rest(onStep = () => {}) {
			sweep ??= (async () => {
				await listing;
				for (const id of candidates) if (!verified.has(id) && !asking.has(id)) tries.delete(id);
				for (let pass = 1; pass <= TRIES; pass++) {
					const queue = candidates.filter((id) => !verified.has(id) && (tries.get(id) || 0) < pass);
					const worker = async () => {
						while (queue.length && !stopped) {
							await check(queue.shift());
							onStep();
						}
					};
					await Promise.all(Array.from({ length: CONCURRENCY }, worker));
				}
			})().finally(() => {
				sweep = null;
				askers.close();
			});
			return sweep;
		},

		stop() {
			stopped = true;
			askers.close();
		}
	};
}
