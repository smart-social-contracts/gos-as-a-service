/** Registry of GOS implementations supported by the create-realm wizard. */

/**
 * @typedef {import('../../scripts/gaas-env.js').GaasEnv} GaasEnv
 */

/** GitHub docs for the Generalized Global Governance (GGG) standard. */
export const GGG_DOCS_URL =
	'https://github.com/smart-social-contracts/realms-gos/blob/main/docs/reference/CORE_ENTITIES.md';

const DEFAULT_GOS_METADATA = {
	'realms-gos': {
		name: 'Realms GOS',
		tagline: '',
		description:
			'A customizable Governance Operating System with a rich ecosystem of codices and extensions such as treasury, justice and more.',
		gggConformance: '1.0'
	},
	'monad-gos': {
		name: 'Monad GOS',
		tagline: 'Law-as-inference — the Monad drafts from citizen wishes',
		description:
			'GGG-compliant Motoko governance on the Internet Computer — citizen wishes, inference, and the Monad.',
		gggConformance: '1.0'
	}
};

/** Casals wasm family names per GOS implementation (gaas-env does not send these). */
const GOS_ARTIFACT_KEYS = {
	'realms-gos': {
		backendWasmKey: 'realm-backend',
		frontendWasmKey: 'realm-assets'
	},
	'monad-gos': {
		backendWasmKey: 'monad-backend',
		frontendWasmKey: 'monad-assets'
	}
};

const DEFAULT_GOS_IMPLEMENTATIONS = [
	{
		id: 'realms-gos',
		name: 'Realms GOS',
		tagline: '',
		description:
			'A customizable Governance Operating System with a rich ecosystem of codices and extensions such as treasury, justice and more.',
		available: true,
		loaderProfile: 'realms-iframe-v1',
		gggConformance: '1.0',
		...GOS_ARTIFACT_KEYS['realms-gos']
	},
	{
		id: 'monad-gos',
		name: 'Monad GOS',
		tagline: 'Law-as-inference — the Monad drafts from citizen wishes',
		description:
			'GGG-compliant Motoko governance on the Internet Computer — citizen wishes, inference, and the Monad.',
		available: true,
		loaderProfile: 'monad-iframe-v1',
		gggConformance: '1.0',
		...GOS_ARTIFACT_KEYS['monad-gos']
	}
];

/**
 * Build GOS implementation list from gaas-env descriptor entries.
 *
 * @param {NonNullable<GaasEnv['gos']>} gosEntries
 * @returns {typeof DEFAULT_GOS_IMPLEMENTATIONS}
 */
export function buildGosImplementationsFromEnv(gosEntries) {
	return gosEntries.map((entry) => {
		const meta = DEFAULT_GOS_METADATA[entry.implementation] || {
			name: entry.implementation,
			tagline: '',
			description: '',
			gggConformance: null
		};
		const artifactKeys = GOS_ARTIFACT_KEYS[entry.implementation] || {
			backendWasmKey: 'realm-backend',
			frontendWasmKey: 'realm-assets'
		};
		return {
			id: entry.implementation,
			name: meta.name,
			tagline: meta.tagline,
			description: meta.description,
			available: entry.available ?? false,
			loaderProfile: entry.loader_profile ?? null,
			gggConformance: meta.gggConformance ?? null,
			...artifactKeys,
			...(entry.version ? { defaultVersion: entry.version } : {})
		};
	});
}

/**
 * @param {GaasEnv | undefined} [gaasEnv]
 * @returns {typeof DEFAULT_GOS_IMPLEMENTATIONS}
 */
export function resolveGosImplementations(gaasEnv) {
	if (gaasEnv?.gos?.length) {
		return buildGosImplementationsFromEnv(gaasEnv.gos);
	}
	return DEFAULT_GOS_IMPLEMENTATIONS;
}

/**
 * @returns {GaasEnv | undefined}
 */
function runtimeGaasEnv() {
	return typeof __GAAS_ENV__ !== 'undefined' ? __GAAS_ENV__ : undefined;
}

export const GOS_IMPLEMENTATIONS = resolveGosImplementations(runtimeGaasEnv());

/**
 * The GOS on until the registry says otherwise, as the registry itself defaults (core/gos_availability.py): Realms
 * GOS only, so another GOS shows as "Not available" until the admin turns it on with `configure`'s `enabled_gos`.
 */
export const DEFAULT_ENABLED_GOS = ['realms-gos'];

/**
 * The list with `available` as the registry admin decides: a GOS is offered when this build has it (its own
 * `available`) and the registry's `enabled_gos` names it.
 *
 * @param {typeof GOS_IMPLEMENTATIONS} list
 * @param {string[] | null | undefined} enabledGos from the registry's runtime flags; null when it has not said
 * @returns {typeof GOS_IMPLEMENTATIONS}
 */
export function withEnabledGos(list, enabledGos) {
	const enabled = new Set(Array.isArray(enabledGos) ? enabledGos : DEFAULT_ENABLED_GOS);
	return list.map((impl) => ({ ...impl, available: Boolean(impl.available) && enabled.has(impl.id) }));
}

/** Wizard step definitions — platform concerns only; realm setup happens post-deploy. */
export const WIZARD_STEPS = [
	{ id: 'platform', label: 'Platform' },
	{ id: 'basics', label: 'Basics' },
	{ id: 'subnet', label: 'Subnet' },
	{ id: 'deploy', label: 'Review & Deploy' }
];

/** Index of Review & Deploy — used when resuming a draft after a failed deploy. */
export const DEPLOY_WIZARD_STEP = WIZARD_STEPS.findIndex((step) => step.id === 'deploy');

/**
 * @param {number} [stepIndex]
 * @returns {string}
 */
export function wizardStepLabel(stepIndex) {
	return WIZARD_STEPS[stepIndex]?.label || `Step ${(stepIndex || 0) + 1}`;
}

/**
 * @param {string} [id]
 * @returns {typeof GOS_IMPLEMENTATIONS[number]|undefined}
 */
export function getGosImplementation(id) {
	if (!id) return undefined;
	return GOS_IMPLEMENTATIONS.find((impl) => impl.id === id);
}

/**
 * GOS implementations that claim GGG conformance (the GGG-architecture guests).
 *
 * @param {typeof GOS_IMPLEMENTATIONS} [list]
 */
export function gggGosImplementations(list = GOS_IMPLEMENTATIONS) {
	return list.filter((impl) => Boolean(impl.gggConformance));
}

/**
 * GOS implementations that are not GGG-architecture.
 *
 * @param {typeof GOS_IMPLEMENTATIONS} [list]
 */
export function otherGosImplementations(list = GOS_IMPLEMENTATIONS) {
	return list.filter((impl) => !impl.gggConformance);
}

/**
 * Steps visible for the chosen GOS implementation.
 *
 * @param {string} [_gosImplementationId]
 * @returns {typeof WIZARD_STEPS}
 */
export function visibleWizardSteps(_gosImplementationId) {
	return WIZARD_STEPS;
}

/**
 * Whether the wizard should render a version `<select>` (multiple choices).
 *
 * @param {Array<{ value: string, label: string }>} [options]
 */
export function shouldShowVersionPicker(options) {
	return Array.isArray(options) && options.length > 1;
}

/**
 * When exactly one version is available, return that option for read-only display.
 *
 * @param {Array<{ value: string, label: string }>} [options]
 * @returns {{ value: string, label: string }|null}
 */
export function soleDeployVersionOption(options) {
	if (!Array.isArray(options) || options.length !== 1) return null;
	return options[0];
}

/** Normalize version for GOS manifest: semver without leading v, or `main`. */
export function normalizeGosDeployVersion(version) {
	const v = (version || '').trim();
	if (!v || v === 'latest') return 'main';
	if (v === 'main') return 'main';
	return v.replace(/^v/, '');
}

/**
 * Build the top-level `gos` block for a deployment manifest.
 *
 * @param {string} [gosImplementationId]
 * @param {string} [deployVersion]
 */
export function buildGosManifestBlock(gosImplementationId, deployVersion) {
	const gosImpl = getGosImplementation(gosImplementationId) || getGosImplementation('realms-gos');
	const version = normalizeGosDeployVersion(deployVersion);
	return {
		implementation: gosImpl.id,
		version,
		ggg_conformance: gosImpl.gggConformance,
		loader_profile: gosImpl.loaderProfile
	};
}
