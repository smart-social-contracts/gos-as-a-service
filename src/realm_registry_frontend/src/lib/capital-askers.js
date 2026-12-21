/**
 * Asks many canisters for their capital in web workers.
 *
 * Every answer is checked against the Internet Computer's signatures, about
 * 0.1 s of pure computation. For a realm with 85 quarters that is ten seconds
 * on the page's only thread, where it also makes the other answers time out.
 */
const MAX_WORKERS = 4;

function startWorker() {
	return new Worker(new URL('./capital-asker.worker.js', import.meta.url), { type: 'module' });
}

/**
 * @param {(canisterId: string) => Promise<string>} askHere asks on this thread, where there are no workers
 * @param {{ start?: () => Worker, size?: number }} [options]
 */
export function createCapitalAskers(
	askHere,
	{
		start = typeof Worker === 'undefined' ? null : startWorker,
		size = Math.max(1, Math.min(MAX_WORKERS, (globalThis.navigator?.hardwareConcurrency || 2) - 1))
	} = {}
) {
	let workers = [];
	let broken = !start;
	let turn = 0;
	let lastId = 0;
	/** Questions without an answer yet, by number. */
	const open = new Map();

	/** End the workers; what becomes of the open questions is the caller's choice. */
	function close(settle = ({ resolve }) => resolve('')) {
		for (const worker of workers) worker.terminate();
		workers = [];
		const left = [...open.values()];
		open.clear();
		left.forEach(settle);
	}

	function startAll() {
		workers = Array.from({ length: size }, () => {
			const worker = start();
			worker.onmessage = ({ data }) => {
				open.get(data.id)?.resolve(data.capital);
				open.delete(data.id);
			};
			// The script did not load or threw: ask here from now on, the open questions too.
			worker.onerror = (event) => {
				console.warn('[delegation] no background check, asking on the page instead:', event?.message || event);
				broken = true;
				close(({ canisterId, resolve }) => resolve(askHere(canisterId)));
			};
			return worker;
		});
	}

	return {
		ask(canisterId) {
			if (!broken && !workers.length) {
				try {
					startAll();
				} catch (err) {
					console.warn('[delegation] no background check, asking on the page instead:', err);
					broken = true;
				}
			}
			if (broken) return askHere(canisterId);
			return new Promise((resolve) => {
				const id = ++lastId;
				open.set(id, { canisterId, resolve });
				workers[turn++ % workers.length].postMessage({ id, canisterId });
			});
		},
		/** Drop the workers. A question still open reads as no capital; the next one starts them again. */
		close: () => close()
	};
}
