import { buildGosManifestBlock } from './gos-implementations.js';

export function slugify(name) {
  return (
    (name || 'realm')
      .normalize('NFKD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 48) || 'realm'
  );
}

/** Normalize version for Casals wasm keys: semver without leading v, or `main`. */
export function normalizeDeployVersion(version) {
  const v = (version || '').trim();
  if (!v || v === 'latest') return 'main';
  if (v === 'main') return 'main';
  return v.replace(/^v/, '');
}

/**
 * File name of a realms-gos release asset. From v0.6.1 on the release stamps
 * the tag on every name (realm_backend.wasm.gz ships as
 * realm-backend-v0.6.1.wasm.gz); older releases keep the unversioned names.
 */
export function realmsReleaseAssetName(name, tag) {
  const m = /^v?(\d+)\.(\d+)\.(\d+)/.exec((tag || '').trim());
  if (!m) return name;
  const [major, minor, patch] = m.slice(1).map(Number);
  const stamped = major > 0 || minor > 6 || (minor === 6 && patch >= 1);
  if (!stamped) return name;
  const dot = name.indexOf('.');
  const stem = dot < 0 ? name : name.slice(0, dot);
  const ext = dot < 0 ? '' : name.slice(dot);
  return `${stem.replaceAll('_', '-')}-v${major}.${minor}.${patch}${ext}`;
}

/**
 * Canonical federation portal URL for a realm slug. The portal origin comes
 * from this deployment's config (`/canister_ids.js` → CONFIG.portal_base_url);
 * "" when none is declared, in which case the registry fills in its own
 * configured portal when the slug is claimed.
 */
export function portalUrlForSlug(slug, network, config = {}) {
  const base = (config.portal_base_url || '').replace(/\/$/, '');
  if (!base) return '';
  return `${base}/r/${slugify(slug)}`;
}

export function networkInfra(network, config) {
  const ii_derivation_origin = config.ii_derivation_origin || '';
  if (!ii_derivation_origin) return null;
  return { ii_derivation_origin };
}

function buildCasalsBlock(realmName, config, formData = {}) {
  // Which WASMs a realm runs is declared once by the Deployments
  // stand_template in the GaaS sheet; the wizard only names the stand.
  const block = {
    section: config.casals_section || 'Deployments',
    stand: slugify(realmName),
  };

  const choice = (formData.subnet_choice || 'automatic').toLowerCase();
  if (choice === 'european') {
    block.subnet_type = 'european';
  } else if (choice === 'other') {
    const subnetId = (formData.subnet_id || '').trim();
    if (subnetId) {
      block.subnet = subnetId;
    }
  }

  return block;
}

/**
 * The manifesto and welcome message a form deploys: the user's text, or the
 * default when that box is empty.
 */
export function realmTexts(formData) {
  const name = (formData.name || '').trim();
  const manifesto = formData.manifesto || '';
  const welcome = formData.welcome_message || '';
  return {
    manifesto: manifesto.trim() ? manifesto : `Welcome to ${name}.`,
    welcome_message: welcome.trim() ? welcome : `Welcome to ${name}!`,
  };
}

/**
 * The installer keeps only the first 8,190 characters of the manifest the registry
 * re-encodes with Python's `json.dumps`, which writes every non-ASCII character as a
 * six-character `\uXXXX` escape. A longer manifest is cut mid-JSON and the deployment
 * fails after its stand is built. The cap leaves room under 8,190 for the fields the
 * registry adds and for the spaces Python puts after `,` and `:`.
 */
export const MAX_MANIFEST_ESCAPED_CHARS = 7000;

/** Length of the manifest as Python's `json.dumps` (ensure_ascii) will write it, less its spaces. */
export function escapedManifestSize(manifest) {
  return JSON.stringify(manifest).replace(/[^\x20-\x7e]/g, (c) =>
    `\\u${c.charCodeAt(0).toString(16).padStart(4, '0')}`,
  ).length;
}

/**
 * Build deployment manifest JSON (config-injected for unit tests).
 *
 * Codex, token, and branding are configured in-realm after deploy (issue #8).
 * `options.assistantRequest` ({ id, client_name, delegate }) records which assistant
 * prepared the realm; the registry and installer keep it in the job and ignore it.
 */
export function buildRealmDeploymentManifest(formData, network, config = {}, options = {}) {
  const name = (formData.name || '').trim();
  // The catalog's spelling, in both fields: the registry compares them as text and looks the version's list up by it.
  const deployVersion = String(options.deployVersion || formData.deploy_version || '').trim();
  const useCasals = options.useCasals !== false;

  const realm = {
    name,
    display_name: name,
    ...realmTexts(formData),
    open_registration: false,
    extensions: [],
    // The "Unlisted" box: the registry keeps the realm off the directory and the globe from its
    // registration on, and the realm keeps the setting, which it can change later. Absent is listed.
    ...(formData.unlisted === true ? { unlisted: true } : {}),
  };

  const gosImplId = formData.gos_implementation || 'realms-gos';

  const manifest = {
    name,
    network: network || '',
    deploy_mode: 'install',
    deploy_scope: 'both',
    deploy_version: deployVersion,
    gos: { ...buildGosManifestBlock(gosImplId, deployVersion), version: deployVersion },
    realm,
  };

  if (useCasals) {
    manifest.casals = buildCasalsBlock(name, config, formData);
  }

  const infra = networkInfra(network, config);
  if (infra) manifest.infra = infra;

  if (config.can_test_mode === true) {
    manifest.can_test_mode = true;
  }

  const gosEnvironment = (config.gos_environment || '').trim().toLowerCase();
  if (gosEnvironment) {
    manifest.gos_environment = gosEnvironment;
  }

  // Test flags are the registry's to stamp (apply_env_inheritance, from the
  // environment's casals.json); the wizard sends none of its own.

  const slugInput = (formData.slug || '').trim();
  const federationSlug = slugify(slugInput || name);
  manifest.federation = {
    slug: federationSlug,
    portal_url: portalUrlForSlug(federationSlug, network, config),
  };

  const founder = ((formData.founder || options.founder || '')).trim();
  if (founder) {
    manifest.founder = founder;
  }

  if (options.assistantRequest) {
    manifest.assistant_request = options.assistantRequest;
  }

  return manifest;
}
