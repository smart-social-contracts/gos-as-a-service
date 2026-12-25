import { writable, derived, get } from 'svelte/store';
import { readAlphaNotice } from '$lib/alpha-notice.js';
import { backend } from '$lib/canisters.js';

const initial = {
	loading: true,
	network: '',
	testMode: false,
	testModeIIBypass: false,
	testModeUserSelfRegistration: false,
	testModeDemoData: false,
	testModeSkipTerms: false,
	testModeSkipPassportZkproof: false,
	testModeDisableCardBilling: undefined,
	testModeAssistantExperimentalNotice: undefined,
	casalsFrontendCanisterId: '',
	/** The GOS the registry admin has turned on (`enabled_gos`); null until read, or from a registry without it. */
	enabledGos: null,
	/** The Alpha box's words set by the registry admin (`alpha_notice`), {} for the portal's own; false for no box. */
	alphaNotice: readAlphaNotice(undefined),
	error: null
};

function createRegistryRuntimeFlagsStore() {
	const { subscribe, set, update } = writable({ ...initial });

	return {
		subscribe,
		fetch: async () => {
			update((state) => ({ ...state, loading: true, error: null }));
			try {
				const raw = await backend.get_runtime_flags();
				const payload = typeof raw === 'string' ? JSON.parse(raw) : raw;
				if (!payload?.success) {
					throw new Error(payload?.error || 'Failed to fetch registry runtime flags');
				}
				// The test flags count in the portal's test build only (AGENTS.md, "Build variants"):
				// a production build reads them as off whatever the registry says.
				const tb = __GAAS_TEST_BUILD__;
				set({
					loading: false,
					network: payload.network || '',
					testMode: tb && !!payload.test_mode,
					testModeIIBypass: tb && !!payload.test_mode_ii_bypass,
					testModeUserSelfRegistration: tb && !!payload.test_mode_user_self_registration,
					testModeDemoData: tb && !!payload.test_mode_demo_data,
					testModeSkipTerms: tb && !!payload.test_mode_skip_terms,
					testModeSkipPassportZkproof: tb && !!payload.test_mode_skip_passport_zkproof,
					testModeDisableCardBilling:
						typeof payload.test_mode_disable_card_billing === 'boolean'
							? payload.test_mode_disable_card_billing
							: undefined,
					testModeAssistantExperimentalNotice:
						typeof payload.test_mode_assistant_experimental_notice === 'boolean'
							? payload.test_mode_assistant_experimental_notice
							: undefined,
					casalsFrontendCanisterId: payload.casals_frontend_canister_id
						? String(payload.casals_frontend_canister_id).trim()
						: '',
					enabledGos: Array.isArray(payload.enabled_gos)
						? payload.enabled_gos.map((id) => String(id).trim()).filter(Boolean)
						: null,
					alphaNotice: readAlphaNotice(payload.alpha_notice),
					error: null
				});
				if (typeof sessionStorage !== 'undefined' && !(tb && payload.test_mode_ii_bypass)) {
					sessionStorage.removeItem('ii_bypass');
					sessionStorage.removeItem('test_identity_index');
				}
			} catch (error) {
				console.warn('[registry] runtime flags fetch failed:', error);
				update((state) => ({
					...state,
					loading: false,
					error: error instanceof Error ? error.message : String(error)
				}));
			}
		}
	};
}

export const registryRuntimeFlags = createRegistryRuntimeFlagsStore();

export const testMode = derived(registryRuntimeFlags, ($f) => $f.testMode);
export const testModeIIBypass = derived(registryRuntimeFlags, ($f) => $f.testModeIIBypass);
export const testModeUserSelfRegistration = derived(
	registryRuntimeFlags,
	($f) => $f.testModeUserSelfRegistration
);
export const testModeDemoData = derived(registryRuntimeFlags, ($f) => $f.testModeDemoData);
export const testModeSkipTerms = derived(registryRuntimeFlags, ($f) => $f.testModeSkipTerms);
export const testModeSkipPassportZkproof = derived(
	registryRuntimeFlags,
	($f) => $f.testModeSkipPassportZkproof
);
export const testModeDisableCardBilling = derived(
	registryRuntimeFlags,
	($f) => $f.testModeDisableCardBilling
);
export const testModeAssistantExperimentalNotice = derived(
	registryRuntimeFlags,
	($f) => $f.testModeAssistantExperimentalNotice
);

/** Ensure runtime flags are loaded (idempotent). */
let fetchPromise = null;
export async function ensureRegistryRuntimeFlags() {
	if (!fetchPromise) {
		fetchPromise = registryRuntimeFlags.fetch().finally(() => {
			fetchPromise = null;
		});
	}
	return fetchPromise;
}

export function getRegistryRuntimeFlagsSnapshot() {
	return get(registryRuntimeFlags);
}
