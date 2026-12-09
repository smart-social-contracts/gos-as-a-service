import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { deployVersionOptions, isOfferedRelease, resumedDeployVersion } from './deploy-versions.js';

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

test('the options are main and the catalog, the latest release marked', () => {
  assert.deepEqual(deployVersionOptions(CATALOG, ''), [
    { value: 'main', label: 'main (latest from file registry)' },
    { value: '0.9.0', label: '0.9.0 (latest release)' },
    { value: 'v0.8.1', label: 'v0.8.1' },
  ]);
});

test('a build default below the minimum is not offered', () => {
  assert.deepEqual(values(deployVersionOptions(CATALOG, 'v0.8.0')), ['main', '0.9.0', 'v0.8.1']);
  assert.deepEqual(values(deployVersionOptions(CATALOG, 'v0.8.1-rc2')), ['main', '0.9.0', 'v0.8.1']);
  const raised = { success: true, min_version: '0.8.2', versions: [{ version: '0.9.0', is_latest: true }] };
  assert.deepEqual(values(deployVersionOptions(raised, 'v0.8.1')), ['main', '0.9.0']);
});

test('a build default that is not a release is not offered', () => {
  assert.deepEqual(values(deployVersionOptions(CATALOG, '0.8.1+build.5')), ['main', '0.9.0', 'v0.8.1']);
  assert.deepEqual(values(deployVersionOptions(CATALOG, 'v08.2.0')), ['main', '0.9.0', 'v0.8.1']);
  assert.deepEqual(values(deployVersionOptions(null, 'nightly')), ['main']);
});

test('a build default at or above the minimum is offered once', () => {
  assert.deepEqual(values(deployVersionOptions(CATALOG, 'v0.8.2')), ['main', '0.9.0', 'v0.8.1', '0.8.2']);
  assert.deepEqual(values(deployVersionOptions(CATALOG, '0.9.0')), ['main', '0.9.0', 'v0.8.1']);
});

test('without a minimum from the registry the build default is offered as before', () => {
  const olderRegistry = { success: true, versions: [{ version: '0.7.2', is_latest: true }] };
  assert.deepEqual(values(deployVersionOptions(olderRegistry, 'v0.6.0')), ['main', '0.7.2', '0.6.0']);
  assert.deepEqual(values(deployVersionOptions(null, 'v0.6.0')), ['main', '0.6.0']);
  assert.deepEqual(values(deployVersionOptions(null, '')), ['main']);
});

test('a draft naming a release the catalog no longer offers resumes on the latest release', () => {
  const options = deployVersionOptions(CATALOG, 'v0.8.0');
  assert.equal(resumedDeployVersion(options, '0.8.0'), '0.9.0');
  assert.equal(resumedDeployVersion(options, 'v0.7.2'), '0.9.0');
});

test('a draft falls back to the highest release, not the one published last', () => {
  // A patch to the 0.8 line published after 0.9.0 comes first in the catalog.
  const patched = { success: true, min_version: '0.8.1', versions: [
    { version: '0.8.3', is_latest: true }, { version: '0.9.0', is_latest: false }, { version: '0.8.1', is_latest: false },
  ] };
  assert.equal(resumedDeployVersion(deployVersionOptions(patched, ''), '0.8.0'), '0.9.0');
  assert.equal(resumedDeployVersion(deployVersionOptions(patched, 'v0.10.0'), '0.8.0'), '0.10.0');
});

test('a draft falls back to a final release before a release candidate', () => {
  const candidate = { success: true, min_version: '0.8.1', versions: [
    { version: '0.9.0-rc1', is_latest: true }, { version: '0.8.2', is_latest: false },
  ] };
  assert.equal(resumedDeployVersion(deployVersionOptions(candidate, ''), '0.8.0'), '0.8.2');
  const candidates = { success: true, min_version: '0.8.1', versions: [
    { version: '0.9.0-rc.2', is_latest: true }, { version: '0.9.0-rc.10', is_latest: false },
  ] };
  assert.equal(resumedDeployVersion(deployVersionOptions(candidates, ''), '0.8.0'), '0.9.0-rc.10');
});

test('a draft naming an offered version keeps it, in the catalog spelling', () => {
  const options = deployVersionOptions(CATALOG, '');
  assert.equal(resumedDeployVersion(options, '0.8.1'), 'v0.8.1');
  assert.equal(resumedDeployVersion(options, 'v0.9.0'), '0.9.0');
  assert.equal(resumedDeployVersion(options, 'main'), 'main');
});

test('a draft resumes on main when no release is offered', () => {
  assert.equal(resumedDeployVersion(deployVersionOptions(null, ''), '0.8.0'), 'main');
});

test('the wizard resumes a loaded draft on an offered version', () => {
  const page = readFileSync(join(here, '../routes/deploy-gos/+page.svelte'), 'utf-8');
  const draftBranch = page.slice(page.indexOf('const loaded = await loadWizardDraft(urlDraft);'));
  assert.match(
    draftBranch.slice(0, draftBranch.indexOf('draftInitialized = true;')),
    /formData\.deploy_version = resumedDeployVersion\(deployVersionOptions, formData\.deploy_version\);/,
  );
});
