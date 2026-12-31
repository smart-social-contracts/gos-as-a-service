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
  svelte: `export { onMount, tick, createEventDispatcher } from 'svelte/internal';`,
  '$lib/i18n': 'export const supportedLocales = []; export function setLocale() {}',
  '$lib/auth.js': `
    const { session, signIns } = globalThis.globeMock;
    export const login = () => new Promise((resolve) => signIns.push((principal) => resolve({ principal })));
    export const isAuthenticated = async () => !!session;
    export const getPrincipal = async () => session;`,
  '$lib/config.js': 'export const getTestModeIIBypass = () => false;',
  '$lib/canisters': 'export const backend = {};',
  '$lib/canisters.js': 'export const backend = {};',
  '$lib/globe/listings.js': `export const fetchListings = async () => ({ realms: [], unlisted: 0 });`,
};

const aliases = [
  ...Object.keys(mockModules).map((name) => ({
    find: new RegExp(`^${name.replace(/[$.*+?^()[\]{}|/\\]/g, '\\$&')}$`),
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

async function openGlobe(t, session = null) {
  const window = new Window({ url: 'https://gos.earth/' });
  const saved = ['window', 'document'].map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]);
  Object.assign(globalThis, { window, document: window.document });
  const visited = [];
  const signIns = [];
  globalThis.globeMock = { session, signIns, visited };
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
  const leave = () => {
    page?.$destroy();
    page = null;
  };
  t.after(async () => {
    leave();
    await server.close();
    await window.happyDOM.close();
    delete globalThis.globeMock;
    for (const [name, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  });
  await (await server.ssrLoadModule('/src/lib/stores/authSession.js')).syncAuthSession();
  const { default: Page } = await server.ssrLoadModule('/src/routes/+page.svelte');
  page = new Page({ target: window.document.body });
  const find = (selector) => window.document.querySelector(selector);
  await waitFor(() => find('.auth-btn'));
  find('.auth-btn').click();
  await waitFor(() => !find('.auth-menu').hidden);
  assert.equal(find('.auth-menu').hidden, false);
  return { window, find, visited, signIns, leave };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 50));

test('signing in on the globe opens My Dashboard', async (t) => {
  const { find, visited, signIns } = await openGlobe(t);
  find('.menu-option-primary').click();
  assert.equal(signIns.length, 1, "Internet Identity opens in the click's own tick");
  signIns[0](MEMBER);
  await waitFor(() => visited.length);
  assert.deepEqual(visited, ['/my-dashboard']);
});

test('a sign-in that was cancelled stays on the globe', async (t) => {
  const { find, visited, signIns } = await openGlobe(t);
  find('.menu-option-primary').click();
  signIns[0](null);
  await settle();
  assert.deepEqual(visited, []);
});

test('opening the globe already signed in stays on the globe', async (t) => {
  const { find, visited } = await openGlobe(t, MEMBER);
  await settle();
  assert.ok(find('.auth-menu a[href="/my-dashboard"]'));
  assert.deepEqual(visited, []);
});

test('a sign-in that ends after leaving the globe does not move the visitor', async (t) => {
  const { find, visited, signIns, leave } = await openGlobe(t);
  find('.menu-option-primary').click();
  leave();
  signIns[0](MEMBER);
  await settle();
  assert.deepEqual(visited, []);
});

test('the globe\'s "/" shortcut ends with the page', async (t) => {
  const { window, leave } = await openGlobe(t);
  const typeSlash = () => {
    const event = new window.KeyboardEvent('keydown', { key: '/', cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };
  assert.equal(typeSlash(), true);
  leave();
  assert.equal(typeSlash(), false);
});

test("on the globe, the hub and the account's menu close each other", async (t) => {
  const { find } = await openGlobe(t);
  find('.logo-hub .corner-btn').click();
  await waitFor(() => find('.hub-panel'));
  assert.ok(find('.hub-panel') && find('.auth-menu').hidden);
  find('.auth-btn').click();
  await waitFor(() => !find('.hub-panel'));
  assert.ok(!find('.hub-panel') && !find('.auth-menu').hidden);
});
