import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

test('the realm panel finds a card by an id it escapes for CSS', () => {
	const src = readFileSync(new URL('./components/RealmPanel.svelte', import.meta.url), 'utf8');
	const selectors = [...src.matchAll(/querySelector\(`([^`]*)`\)/g)].map((m) => m[1]);
	assert.ok(selectors.length, 'RealmPanel has no querySelector');
	for (const s of selectors.filter((x) => x.includes('data-realm-id'))) {
		assert.match(s, /\$\{CSS\.escape\(/, s);
	}
});
