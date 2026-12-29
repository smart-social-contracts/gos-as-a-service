/** Mounts the real deployment page in a DOM (happy-dom), with the installer and the registry mocked. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Window } from 'happy-dom';
import { compile, preprocess } from 'svelte/compiler';
import { createServer } from 'vite';

const frontendRoot = join(dirname(fileURLToPath(import.meta.url)), '../../../..');
const libDir = join(frontendRoot, 'src/lib');
const PAGE = 'https://staging.gos.earth/my-dashboard/deployments?job=job-1';
const PORTAL_URL = 'https://staging.gos.earth/r/new-town/';

const mockModules = {
  '$app/environment': 'export const browser = true; export const building = false; export const dev = false;',
  '$app/navigation': 'export async function goto() {}',
  '$app/stores': `
    import { readable } from 'svelte/store';
    export const page = readable({ url: new URL('${PAGE}'), params: {} });`,
  'svelte-i18n': `
    import { readable, writable } from 'svelte/store';
    export const _ = readable((key) => key);
    export const locale = writable('en');`,
  svelte: `export { onMount, onDestroy, beforeUpdate, afterUpdate, setContext, getContext, hasContext, tick,
    createEventDispatcher, SvelteComponent } from 'svelte/internal';`,
  '$lib/auth.js': `
    export async function isAuthenticated() { return true; }
    export async function getPrincipal() { return { toText: () => 'founder' }; }`,
  '$lib/installer-queue.js': `
    export * from '${join(libDir, 'installer-queue.js')}';
    export async function fetchDeploymentJobStatus() { return globalThis.deploymentMock.job; }
    export async function fetchDeployTaskStatus() { return globalThis.deploymentMock.task; }
    export async function fetchDeploymentManifest() { return globalThis.deploymentMock.manifest || '{}'; }`,
  '$lib/canisters.js': `
    export const backend = { get_realm: async () => ({ Ok: globalThis.deploymentMock.realm }) };`,
  '$lib/wizard-drafts.js': `
    export * from '${join(libDir, 'wizard-drafts.js')}';
    export async function listWizardDrafts() { return []; }`,
  '$lib/realm-stage-client.js': 'export async function fetchRealmStage() { return globalThis.deploymentMock.stage; }',
  '$lib/components/RealmSubnet.svelte': '<span></span>',
};

const aliases = [
  ...Object.keys(mockModules).map((name) => ({
    find: new RegExp(`^${name.replace(/[$.*+?^()[\]{}|/\\]/g, '\\$&')}$`),
    replacement: `\0mock:${name}`,
  })),
  { find: '$lib', replacement: libDir },
];

const plugin = {
  name: 'deployment-page-test',
  enforce: 'pre',
  resolveId: (id) => (id.startsWith('\0mock:') ? id : null),
  load: (id) => (id.startsWith('\0mock:') ? mockModules[id.slice('\0mock:'.length)] : null),
  async transform(code, id) {
    if (!id.endsWith('.svelte')) return null;
    const { code: source } = await preprocess(code, { style: () => ({ code: '' }) }, { filename: id });
    return compile(source, { filename: id, generate: 'dom', css: 'none' }).js;
  },
};

/** The page's document once it shows the deployment of `mock`: { job, task, realm, stage }. */
async function openDeployment(t, mock) {
  const window = new Window({ url: PAGE });
  const names = ['window', 'document', 'localStorage', 'sessionStorage', 'navigator', 'requestAnimationFrame'];
  const saved = names.map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]);
  for (const name of names) {
    Object.defineProperty(globalThis, name, { value: window[name], configurable: true, writable: true });
  }
  globalThis.deploymentMock = mock;
  const server = await createServer({
    configFile: false,
    root: frontendRoot,
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
    resolve: { alias: aliases },
    define: { __GAAS_TEST_BUILD__: 'false' },
    plugins: [plugin],
  });
  let page = null;
  t.after(async () => {
    page?.$destroy();
    await server.close();
    await window.happyDOM.close();
    delete globalThis.deploymentMock;
    for (const [name, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  });
  const { default: Page } = await server.ssrLoadModule('/src/routes/my-dashboard/deployments/+page.svelte');
  page = new Page({ target: window.document.body });
  const started = Date.now();
  while (!window.document.querySelector('.progress-steps') && Date.now() - started < 3000) {
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  return window.document;
}

const SETUP_STEPS = ['setup_install', 'founder_admin', 'setup_infrastructure', 'grant_frontend_access', 'trust_pins'];

/** A realm founded in the portal: `stage` is what the realm answers, `listing_status` what the registry does. */
const deployed = ({ stage = null, listing_status = 'setup', ...job }) => ({
  stage,
  job: {
    job_id: 'job-1',
    status: 'completed',
    realm_name: 'New Town',
    caller_principal: 'founder',
    backend_canister_id: 'epc7x-syaaa-aaaac-bfq3q-cai',
    frontend_canister_id: 'ifvij-qyaaa-aaaac-bfrxq-cai',
    wasm_verified: 2,
    assets_verified: 1,
    ext_deploy_task_id: 'task-1',
    expected_step_count: 5,
    error: '',
    created_at: 1_700_000_000n,
    completed_at: 1_700_000_250n,
    ...job,
  },
  task: {
    total_count: 5,
    completed_count: 5,
    steps: SETUP_STEPS.map((kind, idx) => ({ idx, kind, label: kind, status: 'completed', error: '' })),
  },
  realm: { id: 'epc7x-syaaa-aaaac-bfq3q-cai', name: 'New Town', url: PORTAL_URL, listing_status, unlisted: [] },
});

const text = (element) => element?.textContent.replace(/\s+/g, ' ').trim();
const links = (document, label) => [...document.querySelectorAll('a')].filter((a) => text(a) === label);

test('a realm that is built but not launched: the page says so, next to the way into its setup', async (t) => {
  const document = await openDeployment(t, deployed({ stage: 'setup' }));

  const header = document.querySelector('.progress-header');
  assert.equal(text(header.querySelector('.progress-description')), 'Your realm is built. Set it up to launch it.');
  assert.equal(text(header.querySelector('a')), 'Continue setup →');
  assert.equal(header.querySelector('a').href, PORTAL_URL);
  assert.equal(links(document, 'Visit Realm →').length, 0);

  const steps = [...document.querySelectorAll('.progress-step')].map(text);
  assert.ok(steps.some((step) => step.includes('Preparing the setup 5/5')), steps.join(' | '));
  document.querySelector('.step-toggle').click();
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(document.querySelectorAll('.sub-status').length, 5);
  assert.doesNotMatch(document.body.textContent, /Installing extensions|Installed|Alpha|Verifying software/);
  assert.equal(document.querySelectorAll('.sub-step').length, 8);
  assert.equal(document.querySelectorAll('.sub-step.done').length, 8, 'the canister sub-steps are done too');

  assert.doesNotMatch(document.querySelector('.progress-steps').textContent, /~|\d+s/, 'no stage claims a time');
  assert.match(document.body.textContent, /Total duration\s*4m 10s/);
});

test('a launched realm is visited, not set up, even while the registry still lists it as in setup', async (t) => {
  const document = await openDeployment(t, deployed({ stage: 'alpha' }));

  assert.equal(text(document.querySelector('.progress-description')), 'Your realm is built.');
  assert.equal(links(document, 'Continue setup →').length, 0);
  assert.equal(links(document, 'Visit Realm →')[0].href, PORTAL_URL);
});

test('a realm that does not answer is in setup when the registry says so', async (t) => {
  const document = await openDeployment(t, deployed({}));

  assert.equal(links(document, 'Continue setup →').length, 1);
});

test('a deployment that finished with errors shows them, and no way into the setup', async (t) => {
  const document = await openDeployment(t, deployed({ stage: 'setup', error: 'trust_pins: no list' }));

  assert.equal(text(document.querySelector('.progress-description')), 'trust_pins: no list');
  assert.equal(links(document, 'Continue setup →').length, 0);
  assert.equal(links(document, 'Visit Realm →').length, 1);
});

test('a deployment that failed between its build and its setup keeps the progress of the build', async (t) => {
  const mock = deployed({ status: 'failed', error: 'no list', ext_deploy_task_id: '', expected_step_count: 0 });
  const document = await openDeployment(t, mock);

  assert.equal(text(document.querySelector('.progress-percent')), '42%');
});

test('a deployment whose setup failed crosses that stage and the step, and ticks nothing after it', async (t) => {
  const mock = deployed({ status: 'failed', error: 'founder_admin: refused' });
  Object.assign(mock.task, { status: 'partial', completed_count: 4 });
  Object.assign(mock.task.steps[1], { status: 'failed', error: 'refused' });
  const document = await openDeployment(t, mock);

  const marked = (state) => [...document.querySelectorAll(`.progress-step.${state}`)].map(text);
  assert.deepEqual(marked('failed'), ['✕ Preparing the setup 4/5 ▸']);
  assert.deepEqual(marked('done'), ['✓ Queued', '✓ Creating canisters']);
  assert.equal(text(document.querySelector('.sub-step.failed')), '✕ Make the founder an administrator Failed');
  assert.equal(document.querySelector('.sub-status.failed').title, 'refused');
});

test('a software check that ran is listed', async (t) => {
  const document = await openDeployment(t, deployed({ wasm_verified: 1, actual_wasm_hash: 'ab12' }));

  assert.ok([...document.querySelectorAll('.progress-step.done')].map(text).includes('✓ Verifying software'));
});

test('a running deployment shows no realm setting, no second way back and no empty row of buttons', async (t) => {
  const manifest = JSON.stringify({ name: 'New Town', realm: { name: 'New Town', open_registration: false } });
  const running = deployed({ status: 'provisioning', backend_canister_id: '', completed_at: 0n });
  const document = await openDeployment(t, { ...running, manifest });

  assert.match(document.querySelector('.summary-grid').textContent, /New Town/);
  assert.doesNotMatch(document.querySelector('.summary-grid').textContent, /Registration|Invitation only/);
  assert.equal(document.querySelectorAll('a[href="/my-dashboard?tab=realms"]').length, 1);
  assert.doesNotMatch(document.body.textContent, /refreshes automatically/);
  assert.equal(document.querySelector('.actions'), null);
});
