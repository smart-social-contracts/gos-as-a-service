/** Mounts the real globe page and its header in a DOM (happy-dom); the map, the panels and the canisters are mocked. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Window } from 'happy-dom';
import { compile, preprocess } from 'svelte/compiler';
import { createServer } from 'vite';
import { waitFor } from './my-dashboard/dashboard-harness.js';

const frontendRoot = join(dirname(fileURLToPath(import.meta.url)), '../..');
const MEMBER = { toText: () => 'member-principal' };

const mockModules = {
  '$app/environment': 'export const browser = true;',
  '$app/navigation': 'export async function goto(path) { globalThis.globeMock.visited.push(path); }',
  'svelte-i18n': `
    import { readable, writable } from 'svelte/store';
    export const _ = readable((key) => key);
    export const locale = writable('en');`,
  // Node resolves bare `svelte` to its server build, where onMount never runs.
  svelte: `export { onMount, onDestroy, beforeUpdate, afterUpdate, tick, createEventDispatcher } from 'svelte/internal';`,
  '$lib/i18n': 'export const supportedLocales = []; export function setLocale() {}',
  '$lib/auth.js': `
    const { session, signIn } = globalThis.globeMock;
    export const login = async () => ({ principal: signIn });
    export const ensureTestAuth = async () => null;
    export const isAuthenticated = async () => !!session;
    export const getPrincipal = async () => session;
    export const getTestIdentityIndex = () => null;`,
  '$lib/config.js': 'export const getTestModeIIBypass = () => false;',
  '$lib/canisters': 'export const backend = {};',
  '$lib/globe/listings.js': `
    export const fetchListings = async () => ({ realms: [], unlisted: 0 });
    export const fetchListingDetails = async () => ({});
    export const zoneDataFromDetails = () => ({});`,
};

const aliases = [
  ...Object.keys(mockModules).map((name) => ({
    find: new RegExp(`^${name.replace(/[$.]/g, '\\$&')}$`),
    replacement: `\0mock:${name}`,
  })),
  { find: /^\$lib\/components\/(?!RegistryHeader).*$/, replacement: '\0mock:empty.svelte' },
  { find: '$lib', replacement: join(frontendRoot, 'src/lib') },
];

const plugin = {
  name: 'globe-page-test',
  enforce: 'pre',
  resolveId: (id) => (id.startsWith('\0mock:') ? id : null),
  load: (id) => (id.startsWith('\0mock:') ? (mockModules[id.slice('\0mock:'.length)] ?? '<span></span>') : null),
  async transform(code, id) {
    if (!id.endsWith('.svelte')) return null;
    const { code: source } = await preprocess(code, { style: () => ({ code: '' }) }, { filename: id });
    return compile(source, { filename: id, generate: 'dom', css: 'none' }).js;
  },
};

/** Opens the globe with the stored `session`; signing in answers `signIn`. Returns its document and the pages visited. */
async function openGlobe(t, { session = null, signIn = null }) {
  const window = new Window({ url: 'https://gos.earth/' });
  const names = ['window', 'document', 'navigator', 'requestAnimationFrame'];
  const saved = names.map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]);
  for (const name of names) {
    Object.defineProperty(globalThis, name, { value: window[name], configurable: true, writable: true });
  }
  const visited = [];
  globalThis.globeMock = { session, signIn, visited };
  const server = await createServer({
    configFile: false,
    root: frontendRoot,
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
    resolve: { alias: aliases },
    plugins: [plugin],
  });
  let page = null;
  t.after(async () => {
    page?.$destroy();
    await server.close();
    await window.happyDOM.close();
    delete globalThis.globeMock;
    for (const [name, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  });
  const { default: Page } = await server.ssrLoadModule('/src/routes/+page.svelte');
  page = new Page({ target: window.document.body });
  const accountButton = () => window.document.querySelector('.header-right button[aria-expanded]');
  await waitFor(accountButton);
  accountButton().click();
  await waitFor(() => window.document.querySelector('.auth-menu'));
  return { menu: window.document.querySelector('.auth-menu'), visited };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 50));

test('signing in on the globe opens My Dashboard', async (t) => {
  const { menu, visited } = await openGlobe(t, { signIn: MEMBER });
  menu.querySelector('.menu-option-primary').click();
  await waitFor(() => visited.length);
  assert.deepEqual(visited, ['/my-dashboard']);
});

test('a sign-in that was cancelled stays on the globe', async (t) => {
  const { menu, visited } = await openGlobe(t, {});
  menu.querySelector('.menu-option-primary').click();
  await settle();
  assert.deepEqual(visited, []);
});

test('opening the globe already signed in stays on the globe', async (t) => {
  const { menu, visited } = await openGlobe(t, { session: MEMBER });
  await settle();
  assert.ok(menu.querySelector('a[href="/my-dashboard"]'));
  assert.deepEqual(visited, []);
});
