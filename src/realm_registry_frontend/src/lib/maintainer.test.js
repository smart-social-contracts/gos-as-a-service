import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { MAINTAINER_CONTACT_URL, MAINTAINER_ORIGIN } from './maintainer.js';

const here = dirname(fileURLToPath(import.meta.url));
const LOCALES = ['en.json', 'es.json', 'de.json', 'fr.json', 'it.json', 'zh-CN.json'];

test('contact for this portal is the realmsgos.org about page', () => {
	assert.equal(MAINTAINER_ORIGIN, 'https://realmsgos.org');
	assert.equal(MAINTAINER_CONTACT_URL, 'https://realmsgos.org/about#contact');
});

test('about copy names realmsgos.org and points at its contact link', () => {
	const page = readFileSync(join(here, '../routes/about/+page.svelte'), 'utf-8');
	assert.match(page, /MAINTAINER_CONTACT_URL/);
	assert.match(page, /about\.body_before/);
	assert.match(page, /about\.link/);
	const mobileChrome = readFileSync(join(here, 'components/RegistryMobileChrome.svelte'), 'utf-8');
	assert.match(mobileChrome, /href="\/about"/);
	for (const file of LOCALES) {
		const loc = JSON.parse(readFileSync(join(here, 'i18n/locales', file), 'utf-8'));
		assert.equal(loc.about.link, 'realmsgos.org', file);
		assert.match(loc.about.body_before, /\S/);
		assert.match(loc.about.body_after, /\S/);
		assert.ok(loc.hub.about, file);
	}
	const en = JSON.parse(readFileSync(join(here, 'i18n/locales/en.json'), 'utf-8'));
	assert.equal(
		en.about.body_before + en.about.link + en.about.body_after,
		'This website is built and maintained by realmsgos.org. Follow that link to get in touch.'
	);
});

test('desktop footer: no maintainer line; Terms and Privacy sit left of "Built on the Internet Computer"', () => {
	const footer = readFileSync(join(here, 'components/RegistryFooter.svelte'), 'utf-8');
	assert.doesNotMatch(footer, /about\.footer|MAINTAINER_CONTACT_URL/);
	const icRow = footer.match(/<div class="footer-ic">([\s\S]*?)<\/div>/);
	assert.ok(icRow, 'footer-ic row');
	const row = icRow[1];
	const terms = row.indexOf("footer.terms");
	const privacy = row.indexOf("footer.privacy");
	const ic = row.indexOf("footer.built_on_ic");
	assert.ok(terms >= 0 && privacy > terms && ic > privacy, row);
	assert.equal(footer.match(/footer\.terms/g).length, 1);
	assert.equal(footer.match(/footer\.privacy/g).length, 1);
	for (const file of LOCALES) {
		const loc = JSON.parse(readFileSync(join(here, 'i18n/locales', file), 'utf-8'));
		assert.equal(loc.about.footer, undefined, file);
	}
});
