import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import {
  DEPLOY_VERSIONS_UNREADABLE,
  NO_DEPLOY_VERSIONS,
  defaultDeployVersion,
  deployVersionOptions,
  isOfferedRelease,
  noDeployVersionsMessage,
  resumedDeployVersion,
} from './deploy-versions.js';

const here = dirname(fileURLToPath(import.meta.url));

/** `list_versions` as the registry answers it with the minimum at 0.8.1: the older releases are left out. */
const CATALOG = {
  success: true,
  min_version: '0.8.1',
  versions: [
    { version: '0.9.0', is_latest: true },
    { version: 'v0.8.1', is_latest: false },
  ],
};

const values = (options) => options.map((o) => o.value);

test('isOfferedRelease orders releases as semver, with or without a v', () => {
  assert.equal(isOfferedRelease('0.8.0', '0.8.1'), false);
  assert.equal(isOfferedRelease('0.8.0-rc3', '0.8.0'), false);
  assert.equal(isOfferedRelease('0.8.0-rc.2', '0.8.0-rc.10'), false);
  assert.equal(isOfferedRelease('0.8.0-rc.10', '0.8.0-rc3'), false);
  assert.equal(isOfferedRelease('0.9.0', '0.10.0'), false);
  assert.equal(isOfferedRelease('v0.8.1', '0.8.1'), true);
  assert.equal(isOfferedRelease('0.8.1', 'v0.8.1'), true);
  assert.equal(isOfferedRelease('0.8.2-rc1', '0.8.1'), true);
});

test('isOfferedRelease offers only releases, as semver writes them', () => {
  for (const notARelease of ['main', '', '0.8', '0.8.1+build.5', '08.1.0', '0.08.1', '0.8.01', '0.8.1-rc.01',
    '0.8.1-rc..1', '0.8.1-']) {
    assert.equal(isOfferedRelease(notARelease, '0.8.1'), false, notARelease);
    assert.equal(isOfferedRelease(notARelease, undefined), false, notARelease);
  }
  for (const release of ['0.10.0', '10.0.0', '0.8.1-rc.0', '0.8.1-0a', '0.8.1-rc-1']) {
    assert.equal(isOfferedRelease(release, '0.8.0'), true, release);
  }
});

test('isOfferedRelease holds a release to no minimum when the registry sends none', () => {
  assert.equal(isOfferedRelease('0.7.0', undefined), true);
  assert.equal(isOfferedRelease('0.7.0', ''), true);
});

const LISTED = 'ab'.repeat(32);
/** A catalog entry with a list of packages, as `list_versions` sends the versions it offers. */
const listed = (version, is_latest = false) => ({ version, is_latest, packages_lock_sha256: LISTED });

test('the options are the catalog\'s versions with a list, newest first, the latest release marked', () => {
  const catalog = { success: true, min_version: '0.8.1', versions: [listed('0.9.0', true), listed('main'), listed('0.8.1')] };
  assert.deepEqual(deployVersionOptions(catalog), [
    { value: '0.9.0', label: '0.9.0 (latest release)' },
    { value: 'main', label: 'main (development build)' },
    { value: '0.8.1', label: '0.8.1' },
  ]);
});

test('main is offered only when the catalog has it, with a list', () => {
  assert.deepEqual(values(deployVersionOptions({ success: true, versions: [listed('0.9.0', true)] })), ['0.9.0']);
  assert.deepEqual(values(deployVersionOptions({ success: true, versions: [listed('main')] })), ['main']);
});

test('a version without a list is not offered, as a registry from before the lists sends them', () => {
  assert.deepEqual(values(deployVersionOptions(CATALOG)), []);
  const mixed = { success: true, versions: [listed('0.9.0', true), { version: '0.8.2', is_latest: false }] };
  assert.deepEqual(values(deployVersionOptions(mixed)), ['0.9.0']);
});

test('no version is offered when the catalog could not be read or offers none', () => {
  assert.deepEqual(deployVersionOptions(null), []);
  assert.deepEqual(deployVersionOptions({ success: false, error: 'trap' }), []);
  assert.deepEqual(deployVersionOptions({ success: true, versions: [] }), []);
  assert.equal(defaultDeployVersion([]), '');
  assert.equal(resumedDeployVersion([], '0.8.3'), '');
  assert.match(NO_DEPLOY_VERSIONS, /^No version of Realms GOS can be deployed yet/);
});

test('the default is the newest release, not main and not the one published last', () => {
  // A patch to the 0.8 line published after 0.9.0 comes first in the catalog; main was published after both.
  const patched = { success: true, versions: [listed('main'), listed('0.8.3', true), listed('0.9.0'), listed('0.8.1')] };
  assert.equal(defaultDeployVersion(deployVersionOptions(patched)), '0.9.0');
  assert.equal(resumedDeployVersion(deployVersionOptions(patched), ''), '0.9.0');
});

test('the default is a final release before a release candidate', () => {
  const candidate = { success: true, versions: [listed('0.9.0-rc1', true), listed('0.8.2')] };
  assert.equal(defaultDeployVersion(deployVersionOptions(candidate)), '0.8.2');
  const candidates = { success: true, versions: [listed('0.9.0-rc.2', true), listed('0.9.0-rc.10')] };
  assert.equal(defaultDeployVersion(deployVersionOptions(candidates)), '0.9.0-rc.10');
});

test('the default is main when the catalog offers no release', () => {
  assert.equal(defaultDeployVersion(deployVersionOptions({ success: true, versions: [listed('main')] })), 'main');
});

test('a draft naming a version the catalog no longer offers resumes on the default', () => {
  const options = deployVersionOptions({ success: true, versions: [listed('0.9.0', true), listed('0.8.3')] });
  assert.equal(resumedDeployVersion(options, '0.8.2'), '0.9.0');
  assert.equal(resumedDeployVersion(options, 'main'), '0.9.0');
});

test('a draft naming an offered version keeps it, in the catalog spelling', () => {
  const options = deployVersionOptions({ success: true, versions: [listed('0.9.0', true), listed('main')] });
  assert.equal(resumedDeployVersion(options, 'v0.9.0'), '0.9.0');
  assert.equal(resumedDeployVersion(options, 'main'), 'main');
});

test('a new wizard starts on the default the catalog gives', () => {
  const page = readFileSync(join(here, '../routes/deploy-gos/+page.svelte'), 'utf-8');
  const init = page.slice(page.indexOf('async function initWizardDraft()'));
  const beforeDrafts = init.slice(0, init.indexOf('const urlDraft'));
  assert.match(beforeDrafts, /formData\.deploy_version = resumedDeployVersion\(deployVersionOptions, formData\.deploy_version\);/);
  assert.match(page, /deploy_version: '',/);
  assert.doesNotMatch(page, /default_deploy_version/);
});

test('the wizard says so in one sentence when no version can be deployed', () => {
  const page = readFileSync(join(here, '../routes/deploy-gos/+page.svelte'), 'utf-8');
  assert.match(page, /<p class="deploy-version-none" id="deploy-version" role="status">\{noDeployVersions\}<\/p>/);
  assert.match(page, /deployVersionOptions\.length === 0\) \{\n\s*errors\.deploy_version = noDeployVersions;/);
  assert.equal((page.match(/emptyMessage: noDeployVersions \} = await fetchDeployVersions\(\)/g) || []).length, 2);
});

test('the wizard resumes a loaded draft on an offered version', () => {
  const page = readFileSync(join(here, '../routes/deploy-gos/+page.svelte'), 'utf-8');
  const draftBranch = page.slice(page.indexOf('const loaded = await loadWizardDraft(urlDraft);'));
  assert.match(
    draftBranch.slice(0, draftBranch.indexOf('draftInitialized = true;')),
    /formData\.deploy_version = resumedDeployVersion\(deployVersionOptions, formData\.deploy_version\);/,
  );
});


test('a catalog that could not be read is said to be unreadable, not empty', () => {
  for (const unread of [null, undefined, { success: false, error: 'IC0508: canister is stopped' }, { success: true }]) {
    assert.equal(noDeployVersionsMessage(unread), DEPLOY_VERSIONS_UNREADABLE);
    assert.deepEqual(deployVersionOptions(unread), []);
  }
  assert.equal(DEPLOY_VERSIONS_UNREADABLE, 'The versions of Realms GOS could not be loaded. Please reload the page.');
});

test('a catalog that was read and offers none says no version is published with its list', () => {
  assert.equal(noDeployVersionsMessage({ success: true, min_version: '0.8.1', versions: [] }), NO_DEPLOY_VERSIONS);
  assert.equal(noDeployVersionsMessage({ success: true, versions: [{ version: '0.8.2', is_latest: true }] }),
    NO_DEPLOY_VERSIONS);
});
