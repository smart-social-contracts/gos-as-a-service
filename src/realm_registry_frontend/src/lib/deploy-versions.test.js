import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { deployVersionOptions, isReleaseBelow, resumedDeployVersion } from './deploy-versions.js';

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

test('isReleaseBelow orders releases as semver, with or without a v', () => {
  assert.equal(isReleaseBelow('0.8.0', '0.8.1'), true);
  assert.equal(isReleaseBelow('0.8.0-rc3', '0.8.0'), true);
  assert.equal(isReleaseBelow('0.8.0-rc.2', '0.8.0-rc.10'), true);
  assert.equal(isReleaseBelow('0.8.0-rc.10', '0.8.0-rc3'), true);
  assert.equal(isReleaseBelow('0.9.0', '0.10.0'), true);
  assert.equal(isReleaseBelow('v0.8.1', '0.8.1'), false);
  assert.equal(isReleaseBelow('0.8.1', 'v0.8.1'), false);
  assert.equal(isReleaseBelow('0.8.2-rc1', '0.8.1'), false);
});

test('isReleaseBelow holds no version to a minimum that is not a release, nor main to any', () => {
  assert.equal(isReleaseBelow('main', '0.8.1'), false);
  assert.equal(isReleaseBelow('0.7.0', undefined), false);
  assert.equal(isReleaseBelow('0.7.0', ''), false);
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
