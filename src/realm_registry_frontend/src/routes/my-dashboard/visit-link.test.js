/**
 * Renders the real My Dashboard page in a DOM (happy-dom), with its canisters mocked, to check where a realm
 * card's link goes once the registry has answered.
 *
 * The page loads the installer's jobs first and the registry's rows after them, so the cards are drawn before
 * the rows arrive. A test of the helpers alone cannot see whether the cards are drawn again when they do: that is
 * Svelte's reactivity, so the page itself is compiled and mounted here. Vite (already a dev dependency) resolves
 * `$lib` and the mocks; Svelte's compiler builds the browser version of each component.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Window } from 'happy-dom';
import { compile, preprocess } from 'svelte/compiler';
import { createServer } from 'vite';

const here = dirname(fileURLToPath(import.meta.url));
const frontendRoot = join(here, '../../..');
const libDir = join(frontendRoot, 'src/lib');

const PRINCIPAL = 'creator-principal';
const PORTAL = 'https://staging.gos.earth';

const liveRealm = {
  job: {
    job_id: 'job-live',
    realm_name: 'Live Realm',
    status: 'completed',
    caller_principal: PRINCIPAL,
    backend_canister_id: 'aaaaa-live-backend',
    frontend_canister_id: 'bbbbb-live-frontend',
    created_at: 2,
  },
  record: { id: 'aaaaa-live-backend', name: 'Live Realm', url: `${PORTAL}/r/live-realm`, listing_status: 'live' },
};

const realmInSetup = {
  job: {
    job_id: 'job-setup',
    realm_name: 'Realm In Setup',
    status: 'completed',
    caller_principal: PRINCIPAL,
    backend_canister_id: 'mkkas-iiaaa-aaaas-qhidq-cai',
    frontend_canister_id: 'nhee4-haaaa-aaaas-qhiea-cai',
    created_at: 1,
  },
  record: {
    id: 'mkkas-iiaaa-aaaas-qhidq-cai',
    name: 'Realm In Setup',
    url: `${PORTAL}/r/staging-test-20-dec`,
    listing_status: 'setup',
  },
};

/** What the page imports in place of the canisters, the session and SvelteKit. */
const mockModules = {
  '$app/environment': 'export const browser = true; export const building = false; export const dev = false;',
  '$app/navigation': 'export async function goto() {}',
  '$app/stores': `
    import { readable } from 'svelte/store';
    export const page = readable({ url: new URL('${PORTAL}/my-dashboard'), params: {} });`,
  'svelte-i18n': `
    import { readable, writable } from 'svelte/store';
    export const _ = readable((key) => key);
    export const locale = writable('en');`,
  // Node resolves bare `svelte` to its server build, where onMount never runs.
  svelte: `export { onMount, onDestroy, beforeUpdate, afterUpdate, setContext, getContext, hasContext, tick,
    createEventDispatcher, SvelteComponent } from 'svelte/internal';`,
  '$lib/auth.js': `
    export async function isAuthenticated() { return true; }
    export async function getPrincipal() { return { toText: () => '${PRINCIPAL}' }; }
    export async function getIdentity() { return null; }`,
  '$lib/canisters.js': `
    export const backend = new Proxy({}, {
      // Not a promise: \`await getAuthenticatedRegistryActor()\` must give the actor itself.
      get: (_, method) => (method === 'then' ? undefined : (...args) => globalThis.dashboardMock.call(method, args)),
    });
    export async function getAuthenticatedRegistryActor() { return backend; }`,
  '$lib/installer-queue.js': `
    export * from '${join(libDir, 'installer-queue.js')}';
    export async function fetchDeploymentJobsFromInstaller() { return globalThis.dashboardMock.jobs; }`,
  '$lib/user-credits.js': `
    export async function fetchUserBillingSummary() { return { balance: 0, spentThisMonth: 0, predictedThisMonth: 0 }; }`,
  '$lib/realm-stage-client.js': 'export async function fetchDeploymentRealmStages() { return {}; }',
  '$lib/components/RealmSubnet.svelte': '<span></span>',
};

/**
 * Points each mocked import at its mock, and `$lib` at src/lib. Vite would otherwise hand a bare package name such
 * as `svelte-i18n` straight to Node, past any plugin.
 */
const aliases = [
  ...Object.keys(mockModules).map((name) => ({
    find: new RegExp(`^${name.replace(/[$.*+?^()[\]{}|/\\]/g, '\\$&')}$`),
    replacement: `\0mock:${name}`,
  })),
  { find: '$lib', replacement: libDir },
];

/** Serves the mocks, and every `.svelte` file compiled for the browser (styles left out). */
function dashboardTestPlugin() {
  return {
    name: 'dashboard-test',
    enforce: 'pre',
    resolveId(id) {
      return id.startsWith('\0mock:') ? id : null;
    },
    load(id) {
      return id.startsWith('\0mock:') ? mockModules[id.slice('\0mock:'.length)] : null;
    },
    async transform(code, id) {
      if (!id.endsWith('.svelte')) return null;
      // The pages' styles are SCSS, which Svelte's compiler cannot read, and a DOM test needs none.
      const { code: source } = await preprocess(code, { style: () => ({ code: '' }) }, { filename: id });
      return compile(source, { filename: id, generate: 'dom', css: 'none' }).js;
    },
  };
}

function deferred() {
  let resolve;
  const promise = new Promise((r) => (resolve = r));
  return { promise, resolve };
}

async function waitFor(check, timeoutMs = 3000) {
  const start = Date.now();
  while (!check() && Date.now() - start < timeoutMs) {
    await new Promise((r) => setTimeout(r, 10));
  }
}

function visitLinks(document) {
  return [...document.querySelectorAll('a.visit-btn')].map((a) => ({
    href: a.getAttribute('href'),
    label: a.textContent.trim(),
  }));
}

test('a dashboard card links to the realm in the portal once the registry answers after the installer', async (t) => {
  const window = new Window({ url: `${PORTAL}/my-dashboard` });
  const globals = ['window', 'document', 'localStorage', 'sessionStorage', 'navigator', 'requestAnimationFrame'];
  const saved = Object.fromEntries(globals.map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]));
  for (const name of globals) {
    Object.defineProperty(globalThis, name, { value: window[name], configurable: true, writable: true });
  }
  const quiet = { error: console.error, warn: console.warn };
  console.error = console.warn = () => {};

  const registryAnswers = deferred();
  const records = new Map([liveRealm, realmInSetup].map(({ record }) => [record.id, record]));
  globalThis.dashboardMock = {
    jobs: [liveRealm.job, realmInSetup.job],
    async call(method, [id]) {
      if (method !== 'get_realm') throw new Error(`${method} is not mocked`);
      await registryAnswers.promise;
      return records.has(id) ? { Ok: records.get(id) } : { Err: 'not found' };
    },
  };

  const server = await createServer({
    configFile: false,
    root: frontendRoot,
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
    resolve: { alias: aliases },
    define: { __GAAS_TEST_BUILD__: 'false' },
    plugins: [dashboardTestPlugin()],
  });
  t.after(async () => {
    await server.close();
    window.close();
    Object.assign(console, quiet);
    delete globalThis.dashboardMock;
    for (const [name, descriptor] of Object.entries(saved)) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  });

  const { default: Page } = await server.ssrLoadModule('/src/routes/my-dashboard/+page.svelte');
  const page = new Page({ target: window.document.body });
  t.after(() => page.$destroy());

  // Drawn from the installer's jobs alone: the registry has not answered yet.
  await waitFor(() => visitLinks(window.document).length === 2);
  assert.deepEqual(visitLinks(window.document), [
    { href: 'https://bbbbb-live-frontend.icp0.io', label: 'Visit Realm →' },
    { href: 'https://nhee4-haaaa-aaaas-qhiea-cai.icp0.io', label: 'Visit Realm →' },
  ]);

  const inThePortal = [
    { href: `${PORTAL}/r/live-realm/`, label: 'Visit Realm →' },
    { href: `${PORTAL}/r/staging-test-20-dec/`, label: 'Continue setup →' },
  ];
  registryAnswers.resolve();
  await waitFor(() => JSON.stringify(visitLinks(window.document)) === JSON.stringify(inThePortal));
  assert.deepEqual(visitLinks(window.document), inThePortal);
});

