import assert from 'node:assert/strict';
import test from 'node:test';
import {
  GOS_IMPLEMENTATIONS,
  GGG_DOCS_URL,
  buildGosImplementationsFromEnv,
  buildGosManifestBlock,
  getGosImplementation,
  gggGosImplementations,
  otherGosImplementations,
  normalizeGosDeployVersion,
  resolveGosImplementations,
  withEnabledGos,
  shouldShowVersionPicker,
  soleDeployVersionOption,
  visibleWizardSteps,
  wizardStepLabel,
  DEPLOY_WIZARD_STEP,
  WIZARD_STEPS,
} from './gos-implementations.js';

/** The list a build with no gaas-env descriptor offers: Realms GOS and Monad GOS, both built in. */
const DEFAULT_GOS_IMPLEMENTATIONS_FOR_TEST = resolveGosImplementations(undefined);

test('registry includes realms-gos as available with realms-iframe-v1 loader', () => {
  const realms = GOS_IMPLEMENTATIONS.find((impl) => impl.id === 'realms-gos');
  assert.ok(realms);
  assert.equal(realms.available, true);
  assert.equal(realms.loaderProfile, 'realms-iframe-v1');
  assert.equal(realms.gggConformance, '1.0');
  assert.match(realms.description, /customizable Governance Operating System/);
});

test('registry includes monad-gos as available with monad-iframe-v1 loader', () => {
  const monadGos = GOS_IMPLEMENTATIONS.find((impl) => impl.id === 'monad-gos');
  assert.ok(monadGos);
  assert.equal(monadGos.available, true);
  assert.equal(monadGos.loaderProfile, 'monad-iframe-v1');
  assert.equal(monadGos.gggConformance, '1.0');
});

test('GGG docs URL points at the GitHub GGG entity reference', () => {
  assert.match(GGG_DOCS_URL, /github.com\/smart-social-contracts\/realms/);
  assert.match(GGG_DOCS_URL, /CORE_ENTITIES.md/);
});

test('gggGosImplementations lists GGG-architecture GOS; other is empty by default', () => {
  const ggg = gggGosImplementations(GOS_IMPLEMENTATIONS);
  const other = otherGosImplementations(GOS_IMPLEMENTATIONS);
  assert.ok(ggg.some((impl) => impl.id === 'realms-gos'));
  assert.equal(other.length, 0);
});

test('getGosImplementation returns matching entry or undefined', () => {
  assert.equal(getGosImplementation('realms-gos')?.name, 'Realms GOS');
  assert.equal(getGosImplementation('monad-gos')?.available, true);
  assert.equal(getGosImplementation('unknown'), undefined);
  assert.equal(getGosImplementation(), undefined);
});

test('WIZARD_STEPS is Platform, Basics, Subnet, Review & Deploy', () => {
  assert.deepEqual(
    WIZARD_STEPS.map((s) => s.id),
    ['platform', 'basics', 'subnet', 'deploy'],
  );
  assert.deepEqual(
    WIZARD_STEPS.map((s) => s.label),
    ['Platform', 'Basics', 'Subnet', 'Review & Deploy'],
  );
  assert.equal(DEPLOY_WIZARD_STEP, 3);
  assert.equal(wizardStepLabel(0), 'Platform');
  assert.equal(wizardStepLabel(1), 'Basics');
  assert.equal(wizardStepLabel(2), 'Subnet');
  assert.equal(wizardStepLabel(3), 'Review & Deploy');
  assert.equal(wizardStepLabel(99), 'Step 100');
});

test('visibleWizardSteps includes the subnet step for every GOS', () => {
  const steps = visibleWizardSteps('realms-gos');
  assert.deepEqual(steps.map((s) => s.id), ['platform', 'basics', 'subnet', 'deploy']);

  const monadGosSteps = visibleWizardSteps('monad-gos');
  assert.deepEqual(monadGosSteps.map((s) => s.id), ['platform', 'basics', 'subnet', 'deploy']);
});

test('buildGosManifestBlock includes correct fields for realms-gos', () => {
  const block = buildGosManifestBlock('realms-gos', '0.4.0');
  assert.equal(block.implementation, 'realms-gos');
  assert.equal(block.version, '0.4.0');
  assert.equal(block.ggg_conformance, '1.0');
  assert.equal(block.loader_profile, 'realms-iframe-v1');
});

test('buildGosManifestBlock includes correct fields for monad-gos', () => {
  const block = buildGosManifestBlock('monad-gos', '0.4.0');
  assert.equal(block.implementation, 'monad-gos');
  assert.equal(block.version, '0.4.0');
  assert.equal(block.ggg_conformance, '1.0');
  assert.equal(block.loader_profile, 'monad-iframe-v1');
});

test('buildGosManifestBlock version reflects deploy_version', () => {
  assert.equal(buildGosManifestBlock('realms-gos', '1.2.3').version, '1.2.3');
  assert.equal(buildGosManifestBlock('realms-gos', 'v0.5.1').version, '0.5.1');
  assert.equal(buildGosManifestBlock('realms-gos', 'main').version, 'main');
});

test('normalizeGosDeployVersion strips leading v and maps latest to main', () => {
  assert.equal(normalizeGosDeployVersion('v0.5.1'), '0.5.1');
  assert.equal(normalizeGosDeployVersion('latest'), 'main');
});

test('shouldShowVersionPicker is true only when multiple options exist', () => {
  assert.equal(shouldShowVersionPicker([]), false);
  assert.equal(shouldShowVersionPicker([{ value: 'main', label: 'main' }]), false);
  assert.equal(
    shouldShowVersionPicker([
      { value: 'main', label: 'main' },
      { value: '0.4.0', label: '0.4.0' },
    ]),
    true,
  );
  assert.equal(shouldShowVersionPicker(null), false);
});

test('soleDeployVersionOption returns the single option or null', () => {
  const only = { value: 'main', label: 'main (latest from file registry)' };
  assert.deepEqual(soleDeployVersionOption([only]), only);
  assert.equal(soleDeployVersionOption([]), null);
  assert.equal(
    soleDeployVersionOption([
      { value: 'main', label: 'main' },
      { value: '0.4.0', label: '0.4.0' },
    ]),
    null,
  );
});

test('buildGosImplementationsFromEnv maps gaas-env gos entries', () => {
  const list = buildGosImplementationsFromEnv([
    {
      implementation: 'realms-gos',
      version: 'v0.3.1',
      loader_profile: 'realms-iframe-v1',
      available: true,
    },
  ]);
  assert.equal(list.length, 1);
  assert.equal(list[0].id, 'realms-gos');
  assert.equal(list[0].available, true);
  assert.equal(list[0].loaderProfile, 'realms-iframe-v1');
});

test('resolveGosImplementations falls back to defaults without gaas-env', () => {
  const list = resolveGosImplementations(undefined);
  assert.equal(list.length, 2);
  assert.ok(list.some((impl) => impl.id === 'realms-gos'));
  assert.ok(list.some((impl) => impl.id === 'monad-gos'));
});

test('only Realms GOS is offered until the registry admin turns another GOS on', () => {
	const list = withEnabledGos(DEFAULT_GOS_IMPLEMENTATIONS_FOR_TEST, null);
	assert.deepEqual(
		list.map((impl) => [impl.id, impl.available]),
		[
			['realms-gos', true],
			['monad-gos', false]
		]
	);
	assert.deepEqual(
		withEnabledGos(DEFAULT_GOS_IMPLEMENTATIONS_FOR_TEST, ['realms-gos']).map((impl) => impl.available),
		[true, false]
	);
});

test('the registry admin turns Monad GOS on, or Realms GOS off', () => {
	assert.deepEqual(
		withEnabledGos(DEFAULT_GOS_IMPLEMENTATIONS_FOR_TEST, ['realms-gos', 'monad-gos']).map((impl) => impl.available),
		[true, true]
	);
	assert.deepEqual(
		withEnabledGos(DEFAULT_GOS_IMPLEMENTATIONS_FOR_TEST, ['monad-gos']).map((impl) => impl.available),
		[false, true]
	);
	assert.deepEqual(
		withEnabledGos(DEFAULT_GOS_IMPLEMENTATIONS_FOR_TEST, []).map((impl) => impl.available),
		[false, false]
	);
});

test('a GOS this build does not have stays off, whatever the registry says', () => {
	const built = [
		{ id: 'realms-gos', available: true },
		{ id: 'monad-gos', available: false }
	];
	assert.deepEqual(
		withEnabledGos(built, ['realms-gos', 'monad-gos']).map((impl) => impl.available),
		[true, false]
	);
	assert.equal(built[1].available, false, 'the list it is given is left as it was');
});
