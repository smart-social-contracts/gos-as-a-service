/**
 * The Realms GOS versions the create-realm wizard offers: the versions in the registry's catalog (`list_versions`),
 * which are those with a list of packages (`packages_lock_sha256`), `main` included when it has one. The catalog
 * leaves out every other version, which `request_deployment` refuses; the wizard offers none the catalog does not,
 * and writes each as the catalog does.
 */
import { matchDeployVersion } from './assistant-deploy-request.js';

export const BRANCH_VERSION = 'main';

/** What the wizard says when the catalog offers no version: no new realm can be deployed until one is published. */
export const NO_DEPLOY_VERSIONS =
  'No version of Realms GOS can be deployed yet: the platform has not published one with its list of packages. ' +
  'Please try again later.';

/** What the wizard says when the catalog could not be read: whether any version is offered is not known. */
export const DEPLOY_VERSIONS_UNREADABLE = 'The versions of Realms GOS could not be loaded. Please reload the page.';

/** Why the wizard offers no version, given the registry's `list_versions` reply (null when it could not be read). */
export function noDeployVersionsMessage(catalog) {
  return catalog?.success === true && Array.isArray(catalog.versions) ? NO_DEPLOY_VERSIONS : DEPLOY_VERSIONS_UNREADABLE;
}

// Semver without build metadata: numbers without a leading zero, pre-release identifiers non-empty.
const NUMBER = '(?:0|[1-9]\\d*)';
const PRE_RELEASE_ID = `(?:${NUMBER}|\\d*[A-Za-z-][0-9A-Za-z-]*)`;
const RELEASE = new RegExp(
  `^v?(${NUMBER})\\.(${NUMBER})\\.(${NUMBER})(?:-(${PRE_RELEASE_ID}(?:\\.${PRE_RELEASE_ID})*))?$`,
);

function parseRelease(version) {
  const m = RELEASE.exec((version || '').trim());
  if (!m) return null;
  return { numbers: m.slice(1, 4).map(Number), preRelease: m[4] ? m[4].split('.') : [] };
}

/** Semver precedence of two pre-release identifiers: numbers as numbers, and below words. */
function compareIdentifiers(a, b) {
  const aNumber = /^\d+$/.test(a);
  const bNumber = /^\d+$/.test(b);
  if (aNumber && bNumber) return Number(a) - Number(b);
  if (aNumber !== bNumber) return aNumber ? -1 : 1;
  return a < b ? -1 : a > b ? 1 : 0;
}

/** Semver precedence of two parsed releases: negative when `a` sorts below `b`. */
function compareReleases(a, b) {
  for (let i = 0; i < 3; i++) {
    if (a.numbers[i] !== b.numbers[i]) return a.numbers[i] - b.numbers[i];
  }
  // A release outranks its pre-releases.
  if (!a.preRelease.length || !b.preRelease.length) return b.preRelease.length - a.preRelease.length;
  for (let i = 0; i < Math.min(a.preRelease.length, b.preRelease.length); i++) {
    const order = compareIdentifiers(a.preRelease[i], b.preRelease[i]);
    if (order) return order;
  }
  return a.preRelease.length - b.preRelease.length;
}

/**
 * True when `version` is a release at or above the release `minimum` ("0.8.0-rc3" is below "0.8.0"), as the
 * registry's `is_offered_release`. A registry from before the minimum sends none: then any release is.
 */
export function isOfferedRelease(version, minimum) {
  const release = parseRelease(version);
  const floor = parseRelease(minimum);
  return Boolean(release) && (!floor || compareReleases(release, floor) >= 0);
}

/** The label of a version option: `main` is the development build, and the latest release is marked. */
export function deployVersionLabel(version, isLatest = false) {
  if (version === BRANCH_VERSION) return 'main (development build)';
  return version + (isLatest ? ' (latest release)' : '');
}

/**
 * The wizard's version options from the registry's `list_versions` reply (null when it could not be read): the
 * catalog's versions that have a list of packages, in its order (newest first), as it writes them. None when the
 * catalog could not be read or offers none (`noDeployVersionsMessage`).
 */
export function deployVersionOptions(catalog) {
  const options = [];
  if (catalog?.success && Array.isArray(catalog.versions)) {
    for (const v of catalog.versions) {
      const ver = (v.version || '').trim();
      if (!ver || !v.packages_lock_sha256 || options.some((o) => o.value === ver)) continue;
      options.push({ value: ver, label: deployVersionLabel(ver, v.is_latest) });
    }
  }
  return options;
}

/** The highest release among `options`: a final release before any pre-release, then by semver. */
function highestRelease(options) {
  let best = null;
  for (const { value } of options) {
    const release = parseRelease(value);
    if (!release) continue;
    const final = !release.preRelease.length;
    if (!best || final > best.final || (final === best.final && compareReleases(release, best.release) > 0)) {
      best = { value, release, final };
    }
  }
  return best?.value;
}

/**
 * The version the wizard proposes: the newest release offered, else `main` when it is offered, else "" (nothing can
 * be deployed). The catalog lists by publication date, so its first entry is not always the highest release (a patch
 * to an older line is published after the newer line), and a final release comes before any release candidate.
 */
export function defaultDeployVersion(options) {
  return highestRelease(options) || (options.some((o) => o.value === BRANCH_VERSION) ? BRANCH_VERSION : '');
}

/**
 * The version a wizard deploys: the option its draft names, written as the catalog writes it, else the default
 * (`defaultDeployVersion`). A draft saved before a version stopped being offered (the minimum was raised, or the
 * version has no list of packages) falls back here rather than being refused at the last step, and a draft that named
 * a final release is not moved onto a release candidate while a final one is offered.
 */
export function resumedDeployVersion(options, version) {
  return matchDeployVersion(options, version) || defaultDeployVersion(options);
}
