// Runtime configuration — canister IDs and test mode flags.
//
// Test mode flags are read from the registry backend at runtime via
// get_runtime_flags(), NOT baked in at build time. This matches realm frontends
// and allows set_canister_config_json to flip flags without rebuilding assets.
//
// VITE_* and URL params (?testmode=1&ii_bypass=1) remain as local-dev overrides only
// until get_runtime_flags loads; after that the backend is authoritative.
//
// All of it exists in the portal's test build only (__GAAS_TEST_BUILD__, AGENTS.md
// "Build variants"): in a production build every test getter returns false, so the
// overrides and the code behind them are dropped from the bundle.

import { getRegistryRuntimeFlagsSnapshot } from '$lib/stores/registryRuntimeFlags.js';
import { detectNetwork, getCanisterId, runtimeCanisterIds } from './network.js';
import { isCardBillingDisabled } from './card-billing-flag.js';
import { isAssistantExperimentalNoticeEnabled } from './assistant-experimental-flag.js';
import {
	resolveBillingServiceUrl,
	resolveDeployServiceUrl,
	resolveInternetIdentityUrl,
	resolvePortalBaseUrl
} from './config-resolvers.js';

const viteEnv = typeof import.meta !== 'undefined' && import.meta.env ? import.meta.env : {};

/**
 * @typedef {import('../../scripts/gaas-env.js').GaasEnv} GaasEnv
 */

/**
 * @returns {GaasEnv | undefined}
 */
function runtimeGaasEnv() {
	return typeof __GAAS_ENV__ !== 'undefined' ? __GAAS_ENV__ : undefined;
}

const gaasEnv = runtimeGaasEnv();
const runtimeIds = runtimeCanisterIds();
const network = detectNetwork(undefined, gaasEnv, runtimeIds);
const portalBaseUrl = resolvePortalBaseUrl(viteEnv, gaasEnv, runtimeIds);

function resolveCanTestMode() {
	const fromFlags = gaasEnv?.flags?.can_test_mode;
	const fromRoot = gaasEnv?.can_test_mode;
	const value = fromFlags ?? fromRoot;
	if (value === true) return true;
	if (value === false) return false;
	return undefined;
}

export { resolveBillingServiceUrl, resolveDeployServiceUrl, resolvePortalBaseUrl };

export const CONFIG = {
	internet_identity_url: resolveInternetIdentityUrl(viteEnv, runtimeIds),
	/** Federation portal: login on this origin only — no derivationOrigin pinning. */
	federation_portal: viteEnv.VITE_FEDERATION_PORTAL !== 'false',
	ii_derivation_origin:
		viteEnv.VITE_II_DERIVATION_ORIGIN ||
		(viteEnv.VITE_FEDERATION_PORTAL === 'false' ? portalBaseUrl : ''),
	portal_base_url: portalBaseUrl,
	deploy_queue_network: network,
	billing_service_url: resolveBillingServiceUrl(viteEnv, gaasEnv),
	realm_registry_backend_canister_id:
		getCanisterId('realm_registry_backend') ||
		viteEnv.VITE_REALM_REGISTRY_BACKEND_CANISTER_ID ||
		viteEnv.CANISTER_ID_REALM_REGISTRY_BACKEND ||
		'',
	realm_installer_canister_id:
		getCanisterId('realm_installer') ||
		viteEnv.VITE_REALM_INSTALLER_CANISTER_ID ||
		viteEnv.CANISTER_ID_REALM_INSTALLER ||
		'',
	default_deploy_queue_network: network,
	deploy_release_tag: viteEnv.VITE_DEPLOY_RELEASE_TAG || 'v0.4.0',
	default_deploy_version: viteEnv.VITE_DEFAULT_DEPLOY_VERSION || 'main',
	casals_section: viteEnv.VITE_CASALS_SECTION || 'Deployments',
	deploy_release_checksums: {
		'realm_backend.wasm.gz':
			viteEnv.VITE_DEPLOY_RELEASE_BACKEND_CHECKSUM ||
			'c9c38a714762fe56e53534c488e645351deb7905020001b408f054c034b5c408',
		'realm_frontend.tar.gz':
			viteEnv.VITE_DEPLOY_RELEASE_FRONTEND_CHECKSUM ||
			'58cf46349679f137c9e481aa7831d367ee14f0f6aba78de9b76a2385d5031406'
	},
	deploy_service_url: resolveDeployServiceUrl(viteEnv, gaasEnv),
	file_registry_canister_id:
		getCanisterId('file_registry') ||
		viteEnv.VITE_FILE_REGISTRY_CANISTER_ID ||
		viteEnv.CANISTER_ID_FILE_REGISTRY ||
		'',
	marketplace_canister_id:
		getCanisterId('marketplace_backend') ||
		viteEnv.VITE_MARKETPLACE_CANISTER_ID ||
		viteEnv.CANISTER_ID_MARKETPLACE_BACKEND ||
		'',
	casals_backend_canister_id:
		getCanisterId('casals_backend') ||
		viteEnv.VITE_CASALS_BACKEND_CANISTER_ID ||
		viteEnv.CANISTER_ID_CASALS_BACKEND ||
		'',
	can_test_mode: resolveCanTestMode(),
	gos_environment: (runtimeIds && runtimeIds.gos_environment) || gaasEnv?.name || ''
};

function _readFlag(envKey, urlParam) {
	if (viteEnv[envKey] === 'true') return true;
	if (typeof window !== 'undefined') {
		const params = new URLSearchParams(window.location.search);
		if (params.get(urlParam) === '1') {
			sessionStorage.setItem(urlParam, '1');
			return true;
		}
		if (sessionStorage.getItem(urlParam) === '1') return true;
	}
	return false;
}

function _viteTestMode() {
	return _readFlag('VITE_TEST_MODE', 'testmode');
}

/** True once get_runtime_flags succeeded — backend flags are then authoritative. */
function _runtimeFlagsReady() {
	const flags = getRegistryRuntimeFlagsSnapshot();
	return !flags.loading && !flags.error;
}

function _localDevFlag(envKey, urlParam) {
	if (!_viteTestMode()) return false;
	return _readFlag(envKey, urlParam);
}

export function getTestMode() {
	if (!__GAAS_TEST_BUILD__) return false;
	const flags = getRegistryRuntimeFlagsSnapshot();
	if (_runtimeFlagsReady()) return flags.testMode;
	if (flags.testMode) return true;
	return _viteTestMode();
}

export function getTestModeIIBypass() {
	if (!__GAAS_TEST_BUILD__) return false;
	const flags = getRegistryRuntimeFlagsSnapshot();
	if (_runtimeFlagsReady()) return flags.testModeIIBypass;
	if (flags.testModeIIBypass) return true;
	return _localDevFlag('VITE_TEST_MODE_II_BYPASS', 'ii_bypass');
}

export function getTestModeUserSelfRegistration() {
	if (!__GAAS_TEST_BUILD__) return false;
	const flags = getRegistryRuntimeFlagsSnapshot();
	if (_runtimeFlagsReady()) return flags.testModeUserSelfRegistration;
	if (flags.testModeUserSelfRegistration) return true;
	return _localDevFlag('VITE_TEST_MODE_USER_SELF_REGISTRATION', 'user_self_registration');
}

export function getTestModeDemoData() {
	if (!__GAAS_TEST_BUILD__) return false;
	const flags = getRegistryRuntimeFlagsSnapshot();
	if (_runtimeFlagsReady()) return flags.testModeDemoData;
	if (flags.testModeDemoData) return true;
	return _localDevFlag('VITE_TEST_MODE_DEMO_DATA', 'demo_data');
}

export function getTestModeSkipTerms() {
	if (!__GAAS_TEST_BUILD__) return false;
	const flags = getRegistryRuntimeFlagsSnapshot();
	if (_runtimeFlagsReady()) return flags.testModeSkipTerms;
	if (flags.testModeSkipTerms) return true;
	return _localDevFlag('VITE_TEST_MODE_SKIP_TERMS', 'skip_terms');
}

export function getTestModeSkipPassportZkproof() {
	if (!__GAAS_TEST_BUILD__) return false;
	const flags = getRegistryRuntimeFlagsSnapshot();
	if (_runtimeFlagsReady()) return flags.testModeSkipPassportZkproof;
	if (flags.testModeSkipPassportZkproof) return true;
	return _localDevFlag('VITE_TEST_MODE_SKIP_PASSPORT_ZKPROOF', 'skip_passport_zkproof');
}

export function getTestModeDisableCardBilling() {
	const flags = getRegistryRuntimeFlagsSnapshot();
	return isCardBillingDisabled({
		disableCardBilling: flags.testModeDisableCardBilling,
		network: flags.network || CONFIG.deploy_queue_network
	});
}

export function getTestModeAssistantExperimentalNotice() {
	const flags = getRegistryRuntimeFlagsSnapshot();
	return isAssistantExperimentalNoticeEnabled({
		assistantExperimentalNotice: flags.testModeAssistantExperimentalNotice,
		network: flags.network || CONFIG.deploy_queue_network
	});
}

// Legacy constant exports — always false at import time. Use getters above.
export const TEST_MODE = false;
export const TEST_MODE_II_BYPASS = false;
export const TEST_MODE_USER_SELF_REGISTRATION = false;
export const TEST_MODE_DEMO_DATA = false;
export const TEST_MODE_SKIP_TERMS = false;
export const TEST_MODE_SKIP_PASSPORT_ZKPROOF = false;
export const TEST_MODE_DISABLE_CARD_BILLING = false;
export const TEST_MODE_ASSISTANT_EXPERIMENTAL_NOTICE = false;
