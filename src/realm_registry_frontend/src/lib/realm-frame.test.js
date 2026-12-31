import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { openFramedRealm } from './realm-frame.js';

const DATA = { slug: 'valencia', backend_canister_id: 'glxqs-ciaaa-aaaao-bbv2q-cai' };

function steps({ readInfo }) {
	const seen = { shown: [], branded: [] };
	return {
		seen,
		steps: {
			resolve: async () => DATA,
			readInfo,
			show: (data) => seen.shown.push(data),
			brand: (data, logoUrl) => seen.branded.push([data, logoUrl])
		}
	};
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

test('the realm is shown when its slug resolves, while its capital has not answered the brand read', async () => {
	const { seen, steps: s } = steps({ readInfo: () => new Promise(() => {}) });
	assert.equal(await openFramedRealm('valencia', s), DATA);
	assert.deepEqual(seen.shown, [DATA]);
	await settle();
	assert.deepEqual(seen.branded, []);
});

test('the logo arrives when the capital answers', async () => {
	let answer;
	const { seen, steps: s } = steps({ readInfo: () => new Promise((resolve) => (answer = resolve)) });
	await openFramedRealm('valencia', s);
	answer({ logoUrl: 'https://example.invalid/logo.png' });
	await settle();
	assert.deepEqual(seen.branded, [[DATA, 'https://example.invalid/logo.png']]);
});

test('a brand read that fails or finds no logo leaves the logo empty', async () => {
	for (const readInfo of [async () => null, async () => ({}), async () => { throw new Error('IC0503'); }, () => { throw new Error('sync'); }]) {
		const { seen, steps: s } = steps({ readInfo });
		await openFramedRealm('valencia', s);
		await settle();
		assert.deepEqual(seen.branded, [[DATA, '']]);
	}
});

test('a slug that does not resolve shows nothing and reads nothing', async () => {
	let read = 0;
	const seen = [];
	await assert.rejects(
		openFramedRealm('nowhere', {
			resolve: async () => { throw new Error('unknown slug'); },
			readInfo: async () => { read++; return null; },
			show: (data) => seen.push(data),
			brand: () => seen.push('brand')
		}),
		/unknown slug/
	);
	await settle();
	assert.deepEqual(seen, []);
	assert.equal(read, 0);
});

test('the realm page opens realms through openFramedRealm and never waits for the brand read itself', () => {
	const page = readFileSync(new URL('../routes/r/[slug]/[...path]/+page.svelte', import.meta.url), 'utf8');
	assert.equal(page.match(/openFramedRealm\(slug, \{/g)?.length, 2);
	assert.doesNotMatch(page, /await\s+fetchRealmInfo/);
});

test("the realm's frame may write to the clipboard, so its Copy buttons work, and may not read it", () => {
	const page = readFileSync(new URL('../routes/r/[slug]/[...path]/+page.svelte', import.meta.url), 'utf8');
	const [frame] = page.match(/<iframe[\s\S]*?><\/iframe>/);
	assert.equal(frame.match(/\ballow="([^"]*)"/)?.[1], 'clipboard-write');
});
