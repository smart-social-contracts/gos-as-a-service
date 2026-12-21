/**
 * Read a realm backend the same way whatever GOS runs it: through GGG (`ggg.did`) when the
 * canister implements it, through the pre-GGG Realms GOS methods otherwise.
 *
 * Discovery is ICRC-10: a canister that lists "GGG" in `icrc10_supported_standards` answers the
 * `ggg_` methods. Realms deployed before GGG have no such method, so the call fails and the
 * legacy methods are used.
 *
 * The IDL declares only what the portal reads. Candid lets a caller declare fewer record fields
 * than the canister sends, so `ggg.did` can add fields without breaking this file.
 *
 * Imports are static: delegation.js uses this for the iframe auth bridge (see its note).
 */
import { Actor, HttpAgent } from '@icp-sdk/core/agent';
import { Principal } from '@icp-sdk/core/principal';

const STAGES = ['Setup', 'Alpha', 'Beta', 'Production', 'Deprecation', 'Terminated'];

/** The part of ggg.did the portal reads, plus the pre-GGG methods older realms answer. */
export const idlFactory = ({ IDL }) => {
	const RealmStatus = IDL.Variant(Object.fromEntries(STAGES.map((s) => [s, IDL.Null])));
	const Realm = IDL.Record({
		name: IDL.Text,
		status: RealmStatus,
		logo_url: IDL.Opt(IDL.Text),
		federation_realm_id: IDL.Opt(IDL.Text)
	});
	const GggError = IDL.Variant({
		NotFound: IDL.Null,
		Unauthenticated: IDL.Null,
		Forbidden: IDL.Record({ permission: IDL.Opt(IDL.Text), message: IDL.Text }),
		InvalidArgument: IDL.Text,
		Conflict: IDL.Text,
		Unavailable: IDL.Text,
		GenericError: IDL.Record({ error_code: IDL.Nat, message: IDL.Text })
	});
	const JoinTargets = IDL.Record({
		default: IDL.Opt(IDL.Text),
		targets: IDL.Vec(IDL.Text),
		mode: IDL.Opt(IDL.Text)
	});
	const QuarterInfoReply = IDL.Record({
		success: IDL.Bool,
		data: IDL.Variant({ message: IDL.Text, error: IDL.Text })
	});
	return IDL.Service({
		icrc10_supported_standards: IDL.Func(
			[],
			[IDL.Vec(IDL.Record({ name: IDL.Text, url: IDL.Text }))],
			['query']
		),
		ggg_realm_info: IDL.Func([], [Realm], ['query']),
		ggg_join_targets: IDL.Func([], [IDL.Variant({ Ok: JoinTargets, Err: GggError })], ['query']),
		get_runtime_flags: IDL.Func([], [IDL.Text], ['query']),
		get_join_targets: IDL.Func([], [IDL.Text], ['query']),
		get_quarter_info: IDL.Func([], [QuarterInfoReply], ['query'])
	});
};

/** The local replica this page is served from, or '' on mainnet. Read from `location`: a web worker has no `window`. */
function localReplica() {
	const { protocol, hostname = '', port } = globalThis.location ?? {};
	const name = ['localhost', '127.0.0.1'].find((local) => hostname.endsWith(local));
	return name ? `${protocol}//${name}${port ? `:${port}` : ''}` : '';
}

async function createRealmActor(canisterId) {
	const local = localReplica();
	const agent = new HttpAgent({ host: local || 'https://icp0.io' });
	if (local) {
		try {
			await agent.fetchRootKey();
		} catch {
			/* non-fatal */
		}
	}
	return Actor.createActor(idlFactory, { agent, canisterId: Principal.fromText(canisterId) });
}

const actors = new Map();
const gggSupport = new Map();

function actorFor(canisterId, createActor) {
	if (createActor) return createActor(canisterId);
	if (!actors.has(canisterId)) actors.set(canisterId, createRealmActor(canisterId));
	return actors.get(canisterId);
}

/** Whether the canister lists GGG among its ICRC-10 standards. Asked once per canister. */
export function supportsGgg(actor, canisterId) {
	if (!gggSupport.has(canisterId)) {
		gggSupport.set(
			canisterId,
			actor
				.icrc10_supported_standards()
				.then((standards) => standards.some((s) => s.name === 'GGG'))
				.catch(() => false)
		);
	}
	return gggSupport.get(canisterId);
}

/** Forget what was learned about canisters (tests, or after a realm upgrade). */
export function resetRealmGosClient() {
	actors.clear();
	gggSupport.clear();
}

/**
 * The realm's lifecycle stage (lower case, e.g. "alpha") and logo URL, or null when the canister
 * cannot be read.
 * @param {string} canisterId
 * @param {{ createActor?: (id: string) => any }} [options]
 * @returns {Promise<{ stage: string, logoUrl: string } | null>}
 */
export async function fetchRealmInfo(canisterId, { createActor } = {}) {
	const cid = (canisterId || '').trim();
	if (!cid) return null;
	try {
		const actor = await actorFor(cid, createActor);
		if (await supportsGgg(actor, cid)) {
			const realm = await actor.ggg_realm_info();
			return {
				stage: Object.keys(realm.status)[0].toLowerCase(),
				logoUrl: (realm.logo_url[0] || '').trim()
			};
		}
		const flags = JSON.parse(await actor.get_runtime_flags());
		if (!flags?.success) return null;
		return {
			stage: (flags.realm_stage || 'alpha').trim().toLowerCase(),
			logoUrl: String(flags.logo_url || flags.realm_logo || '').trim()
		};
	} catch (err) {
		const message = err?.message || String(err);
		if (!/not found|IC0301/i.test(message)) console.warn('[realm] could not read', cid, err);
		return null;
	}
}

/**
 * The quarter canisters a realm may route a join to, besides itself. Empty when it has none or
 * cannot say.
 * @param {string} canisterId the realm's capital backend
 * @param {{ createActor?: (id: string) => any }} [options]
 * @returns {Promise<string[]>}
 */
export async function fetchJoinTargets(canisterId, { createActor } = {}) {
	const cid = (canisterId || '').trim();
	if (!cid) return [];
	try {
		const actor = await actorFor(cid, createActor);
		if (await supportsGgg(actor, cid)) {
			const reply = await actor.ggg_join_targets();
			if ('Err' in reply) throw new Error(`ggg_join_targets: ${Object.keys(reply.Err)[0]}`);
			return reply.Ok.targets.map((id) => id.trim()).filter(Boolean);
		}
		const parsed = JSON.parse(await actor.get_join_targets());
		return (parsed?.quarters || []).map((q) => (q?.canister_id || '').trim()).filter(Boolean);
	} catch (err) {
		console.warn('[realm] could not read join targets of', cid, err);
		return [];
	}
}

/** The capital a pre-GGG realm names in get_quarter_info, or '' when it is not a quarter. */
async function legacyFederationCapital(actor) {
	const reply = await actor.get_quarter_info();
	if (!reply.success) throw new Error(`get_quarter_info: ${reply.data.error}`);
	return (JSON.parse(reply.data.message).parent_realm_canister_id || '').trim();
}

/**
 * The capital a quarter says it belongs to, or '' when the canister is not a quarter or cannot be
 * read. It is the canister's own claim: compare it with a canister you trust.
 * @param {string} canisterId
 * @param {{ createActor?: (id: string) => any }} [options]
 * @returns {Promise<string>}
 */
export async function fetchFederationCapital(canisterId, { createActor } = {}) {
	const cid = (canisterId || '').trim();
	if (!cid) return '';
	try {
		const actor = await actorFor(cid, createActor);
		// Not through ICRC-10 first: a realm has up to 500 quarters, and that is a second call to each.
		let realm;
		try {
			realm = await actor.ggg_realm_info();
		} catch {
			return await legacyFederationCapital(actor);
		}
		return (realm.federation_realm_id[0] || '').trim();
	} catch (err) {
		console.warn('[realm] could not read the capital of', cid, err);
		return '';
	}
}
