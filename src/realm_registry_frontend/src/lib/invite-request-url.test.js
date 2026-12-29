import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { ALPHA_INVITE_REQUEST_URL } from './invite-request-url.js';

const here = dirname(fileURLToPath(import.meta.url));

test('alpha invite request URL is the Infomaniak form', () => {
	assert.equal(ALPHA_INVITE_REQUEST_URL, 'https://va87xmcmgum.infomaniak.site');
});

test('a signed-out visitor can ask for an invitation on the deploy page, with the privacy line the form needs', () => {
	const page = readFileSync(join(here, '../routes/deploy-gos/+page.svelte'), 'utf8');
	const button = readFileSync(join(here, 'components/RequestInvitationButton.svelte'), 'utf8');
	const gate = page.slice(page.indexOf('{:else if invitationMode && !isLoggedIn}'));
	assert.match(gate, /<RequestInvitationButton \/>\s*<p[^>]*>\s*\{\$_\('alpha_access\.privacy'\)\}\s*<a href="\/privacy"/);
	assert.match(button, /ALPHA_INVITE_REQUEST_URL/);
	assert.doesNotMatch(page, /oc\.app\/community\/x2nkd-waaaa-aaaar-bhh4q-cai/);
});
