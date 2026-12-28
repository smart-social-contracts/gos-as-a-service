/**
 * Mounts the real My Dashboard page in a DOM (happy-dom), with its canisters mocked, for the tests of what its cards
 * show. Vite (already a dev dependency) resolves `$lib` and the mocks; Svelte's compiler builds the browser version of
 * each component.
 */
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Window } from 'happy-dom';
import { compile, preprocess } from 'svelte/compiler';
import { createServer } from 'vite';

const here = dirname(fileURLToPath(import.meta.url));
const frontendRoot = join(here, '../../..');
const libDir = join(frontendRoot, 'src/lib');

export const PRINCIPAL = 'creator-principal';
export const PORTAL = 'https://staging.gos.earth';

/** What the page imports in place of the canisters, the session and SvelteKit. */
const mockModules = {
  '$app/environment': 'export const browser = true; export const building = false; export const dev = false;',
  '$app/navigation': 'export async function goto() {}',
  '$app/stores': `
    import { readable } from 'svelte/store';
    export const page = readable({ url: new URL(globalThis.dashboardMock.url), params: {} });`,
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
    export async function getIdentity() { return globalThis.dashboardMock.identity; }
    export async function login() {}`,
  '$lib/read-state-proof.js': `
    export async function proveChallenge(_, url) {
      const { origin, searchParams } = new URL(url);
      return { nonce: searchParams.get('operation'), proof: origin };
    }
    export const requestIdNonce = async (id) => id;
    export const signProof = async (_, nonce) => 'proof of ' + nonce;`,
  '$lib/canisters.js': `
    export const backend = new Proxy({}, {
      // Not a promise: \`await getAuthenticatedRegistryActor()\` must give the actor itself.
      get: (_, method) => (method === 'then' ? undefined : (...args) => globalThis.dashboardMock.call(method, args)),
    });
    export async function getAuthenticatedRegistryActor() { return backend; }`,
  '$lib/installer-queue.js': `
    export * from '${join(libDir, 'installer-queue.js')}';
    // Answered by \`call\` too, like the realms' stages below.
    const call = (method) => async (...args) => globalThis.dashboardMock.call(method, args);
    export async function fetchDeploymentJobsFromInstaller() { return globalThis.dashboardMock.jobs; }
    export const retryFailedDeployment = call('retry_deployment');
    export const deleteDeploymentJob = call('delete_deployment_job');
    export const destroyRealmJob = call('destroy_realm');`,
  '$lib/user-credits.js': `
    export async function fetchUserBillingSummary() { return { balance: 0, spentThisMonth: 0, predictedThisMonth: 0 }; }`,
  '$lib/realm-stage-client.js': `
    export async function fetchDeploymentRealmStages() { return (await globalThis.dashboardMock.call('realm_stages', [])) ?? {}; }`,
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

export function deferred() {
  let resolve;
  const promise = new Promise((r) => (resolve = r));
  return { promise, resolve };
}

export async function waitFor(check, timeoutMs = 3000) {
  const start = Date.now();
  while (!check() && Date.now() - start < timeoutMs) {
    await new Promise((r) => setTimeout(r, 10));
  }
}

/**
 * The page, drawn from the installer's `jobs`; `call(method, args)` answers the registry's calls. `route` mounts another
 * page of the portal in its place.
 * @returns {Promise<Window>} the page's window
 */
export async function mountDashboard(t, { jobs, call, identity = null, query = '', route = 'my-dashboard' }) {
  const url = `${PORTAL}/${route}${query}`;
  const window = new Window({ url });
  const globals = ['window', 'document', 'localStorage', 'sessionStorage', 'navigator', 'requestAnimationFrame'];
  const saved = Object.fromEntries(globals.map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]));
  for (const name of globals) {
    Object.defineProperty(globalThis, name, { value: window[name], configurable: true, writable: true });
  }
  const quiet = { error: console.error, warn: console.warn };
  console.error = console.warn = () => {};
  globalThis.dashboardMock = { jobs, call, identity, url };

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
  let page = null;
  // The page first, while its window is open: its components stop their own timers (a deployment in progress ticks).
  t.after(async () => {
    page?.$destroy();
    await server.close();
    await window.happyDOM.close();
    Object.assign(console, quiet);
    delete globalThis.dashboardMock;
    for (const [name, descriptor] of Object.entries(saved)) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  });

  const { default: Page } = await server.ssrLoadModule(`/src/routes/${route}/+page.svelte`);
  page = new Page({ target: window.document.body });
  return window;
}
