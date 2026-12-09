/**
 * The Realms GOS versions the create-realm wizard offers: `main`, the file registry's latest build, then the
 * releases in the registry's catalog (`list_versions`). The catalog already leaves out the releases below the
 * registry's minimum (`min_version`), which `request_deployment` refuses; the wizard holds its own build default
 * to the same rule as the registry (core/release_versions.py): a release, at or above the minimum.
 */
import { matchDeployVersion } from './assistant-deploy-request.js';

export const BRANCH_VERSION = 'main';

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

/**
 * The wizard's version options from the registry's `list_versions` reply (null when it could not be read) and the
 * build's default release tag. The catalog's releases come first after `main`, newest first.
 */
export function deployVersionOptions(catalog, buildTag) {
  const options = [{ value: BRANCH_VERSION, label: 'main (latest from file registry)' }];
  const offer = (value, label) => {
    if (value && !options.some((o) => o.value === value)) options.push({ value, label });
  };
  if (catalog?.success && Array.isArray(catalog.versions)) {
    for (const v of catalog.versions) {
      const ver = (v.version || '').trim();
      offer(ver, ver + (v.is_latest ? ' (latest release)' : ''));
    }
  }
  const buildDefault = (buildTag || '').trim().replace(/^v/, '');
  if (isOfferedRelease(buildDefault, catalog?.min_version)) {
    offer(buildDefault, `${buildDefault} (build default)`);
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
 * The version a resumed wizard draft deploys: the option it names, else the highest release offered, else `main`.
 * A draft saved before the registry's minimum was raised names a release the catalog no longer offers; the draft
 * falls back here rather than being refused at the last step. The catalog lists by publication date, so its first
 * entry is not always the highest release (a patch to an older line is published after the newer line), and a
 * draft that named a final release is not moved onto a release candidate while a final one is offered.
 */
export function resumedDeployVersion(options, version) {
  return matchDeployVersion(options, version) || highestRelease(options) || BRANCH_VERSION;
}
