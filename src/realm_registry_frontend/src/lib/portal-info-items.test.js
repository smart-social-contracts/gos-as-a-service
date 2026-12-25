/** What the portal tells and asks the visitor: a realm's sign-out request, and the assistant's connection steps. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const read = (rel) => readFileSync(new URL(rel, import.meta.url), 'utf8');

test('a realm asks for sign-out and the visitor confirms it before anything is forgotten', () => {
	const src = read('./portal-bridge-host.js');
	const logout = src.slice(src.indexOf("case 'auth:logout':"), src.indexOf("case 'auth:open-login':"));
	const asked = logout.indexOf('window.confirm(');
	assert.ok(asked > 0, 'no confirmation');
	assert.ok(asked < logout.indexOf('handover.forget()') && asked < logout.indexOf('await logout()'));
	assert.match(logout, /if \(!confirmed\) break;/);
});

test('step 3 of connecting an assistant says what the consent page gives: read-only access', () => {
	const steps = read('./components/ConnectClaude.svelte');
	const step3 = steps.match(/connectClaude\.oauth_step3', \{ default: '([^']+)'/)?.[1] ?? '';
	assert.match(step3, /read-only/);
	assert.doesNotMatch(step3, /full access|choose/i);
	const consent = read('../routes/connect/authorize/+page.svelte');
	assert.match(consent, /scope: 'read'/);
});
