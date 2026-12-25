/**
 * The portal's half of the handover to a realm in its frame (portal-bridge-host.js), run with a frame that
 * behaves as a browser's does: a message posted for one origin reaches the frame only while it holds a page of
 * that origin. Each host form the portal frames realms on is covered (federation.js `realmFrontendOrigin`).
 * Vite resolves `$lib`; the session handover, identity and signing are stubs.
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Window } from 'happy-dom';
import { createServer } from 'vite';

const here = dirname(fileURLToPath(import.meta.url));
const frontendRoot = join(here, '../..');
const libDir = join(frontendRoot, 'src/lib');

const REALM = 'bkyz2-fmaaa-aaaaa-qaaaq-cai';
const OTHER_REALM = 'bd3sg-teaaa-aaaaa-qaaba-cai';

const mockModules = {
	'$lib/config.js': 'export const CONFIG = globalThis.bridgeTest.config;',
	'$lib/auth.js': 'export async function getIdentity() { return null; } export async function logout() {}',
	'$lib/delegation.js': 'export function createScopedDelegation() {}',
	'$lib/delegation-targets.js': 'export function createQuarterVerifier() { return {}; }',
	'$lib/session-handover.js': `
		export function createSessionHandover() {
			const requests = globalThis.bridgeTest.requests;
			return {
				request: async (payload) => { requests.push(payload); },
				forget() {},
				wanted: () => false,
				deliveredFrom: () => null,
				resend: async () => {},
			};
		}`,
};

const aliases = [
	...Object.keys(mockModules).map((name) => ({
		find: new RegExp(`^${name.replace(/[$.*+?^()[\]{}|/\\]/g, '\\$&')}$`),
		replacement: `\0mock:${name}`,
	})),
	{ find: '$lib', replacement: libDir },
];

function mocks() {
	return {
		name: 'bridge-test-mocks',
		enforce: 'pre',
		resolveId: (id) => (id.startsWith('\0mock:') ? id : null),
		load: (id) => (id.startsWith('\0mock:') ? mockModules[id.slice('\0mock:'.length)] : null),
	};
}

/** The host forms a portal frames a realm on: where the portal runs, and the origin its realm frame gets. */
const HOST_FORMS = [
	{ name: 'production', portal: 'https://gos.earth/r/syntropia', network: 'ic', realm: `https://${REALM}.raw.icp0.io` },
	{ name: 'staging', portal: 'https://staging.gos.earth/r/syntropia', network: 'staging', realm: `https://${REALM}.raw.icp0.io` },
	{ name: 'demo', portal: 'https://demo.gos.earth/r/syntropia', network: '', realm: `https://${REALM}.raw.icp0.io` },
	{ name: 'portal on 127.0.0.1', portal: 'http://127.0.0.1:8000/r/syntropia', network: 'local', realm: `http://${REALM}.localhost:8000` },
	{ name: 'portal on a localhost canister host', portal: 'http://u6s2n-gx777-77774-qaaba-cai.localhost:4943/r/syntropia', network: 'local', realm: `http://${REALM}.localhost:4943` },
	{ name: 'local network, portal on another host', portal: 'http://192.168.1.20:5173/r/syntropia', network: 'local', realm: `http://${REALM}.localhost:4943` },
];

/** Pages a realm frame may come to hold that are not the realm. */
function strangers(form) {
	const realm = new URL(form.realm);
	return [
		'https://evil.example',
		form.realm.replace(REALM, OTHER_REALM),
		realm.hostname.endsWith('.raw.icp0.io') ? `https://${REALM}.icp0.io` : `${realm.protocol}//${REALM}.localhost:1`,
		'null',
	];
}

async function bridgeHarness(t) {
	globalThis.bridgeTest = { config: { deploy_queue_network: '' }, requests: [] };
	const server = await createServer({
		configFile: false,
		root: frontendRoot,
		logLevel: 'silent',
		appType: 'custom',
		server: { middlewareMode: true, hmr: false, watch: null },
		optimizeDeps: { noDiscovery: true },
		resolve: { alias: aliases },
		plugins: [mocks()],
	});
	const { attachPortalBridge } = await server.ssrLoadModule('/src/lib/portal-bridge-host.js');
	const { realmIframeUrl } = await server.ssrLoadModule('/src/lib/federation.js');
	const saved = ['window', 'document'].map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]);
	const cleanups = [];
	t.after(async () => {
		for (const cleanup of cleanups) cleanup();
		await server.close();
		for (const [name, descriptor] of saved) {
			if (descriptor) Object.defineProperty(globalThis, name, descriptor);
			else delete globalThis[name];
		}
		delete globalThis.bridgeTest;
	});

	/** Opens the portal at `form.portal` with a realm frame that holds a page of `frameOrigin`. */
	return function open(form, frameOrigin) {
		const window = new Window({ url: form.portal });
		for (const name of ['window', 'document']) {
			Object.defineProperty(globalThis, name, { value: window[name], configurable: true, writable: true });
		}
		globalThis.bridgeTest.config.deploy_queue_network = form.network;
		globalThis.bridgeTest.requests.length = 0;
		const received = [];
		const contentWindow = {
			postMessage(data, targetOrigin) {
				// What a browser does: a message for another origin is dropped, with the port it carries.
				if (targetOrigin === '*' || targetOrigin === frameOrigin) received.push(data);
			},
		};
		const iframe = { contentWindow, style: {}, addEventListener() {}, removeEventListener() {} };
		const bridge = attachPortalBridge(iframe, {
			slug: 'syntropia',
			backendCanisterId: 'be2us-64aaa-aaaaa-qaabq-cai',
			frontendCanisterId: REALM,
		});
		const frame = {
			src: realmIframeUrl(REALM, 'syntropia', '/'),
			received,
			hello() {
				window.dispatchEvent(
					new window.MessageEvent('message', {
						data: { type: 'bridge:hello' },
						origin: frameOrigin,
						source: contentWindow,
					})
				);
			},
			/** Asks for the session through the newest channel; each handshake replaces the one before. */
			async askForSession() {
				received
					.at(-1)
					?.port.postMessage({ type: 'auth:request-delegation', payload: { sessionPublicKeyDer: [1] } });
				await new Promise((resolve) => setTimeout(resolve, 20));
				return globalThis.bridgeTest.requests.length;
			},
		};
		cleanups.push(() => {
			bridge.dispose();
			for (const message of received) message.port.close();
			window.close();
		});
		return frame;
	};
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

test('the realm in the portal frame gets the channel and its sign-in, on every host form', async (t) => {
	const open = await bridgeHarness(t);
	for (const form of HOST_FORMS) {
		const frame = open(form, form.realm);
		assert.equal(new URL(frame.src).origin, form.realm, `${form.name}: the frame is put at the realm's origin`);
		await settle();
		frame.hello();
		assert.deepEqual(
			frame.received.map((message) => message.type),
			['bridge:init', 'bridge:init'],
			`${form.name}: one channel on load, one per hello`
		);
		assert.equal(await frame.askForSession(), 1, `${form.name}: the realm's sign-in request is answered`);
	}
});

test('a frame holding any other page gets no channel and no sign-in, on every host form', async (t) => {
	const open = await bridgeHarness(t);
	for (const form of HOST_FORMS) {
		for (const stranger of strangers(form)) {
			const frame = open(form, stranger);
			await settle();
			frame.hello();
			assert.deepEqual(frame.received, [], `${form.name}: ${stranger} gets nothing`);
			assert.equal(await frame.askForSession(), 0);
		}
	}
});
