#!/usr/bin/env node
/**
 * postbuild: the portal runs its own scripts and no others. dist/.ic-assets.json5's script-src names 'self', blob:
 * (the map's workers) and the sha256 of each inline script the built pages hold (SvelteKit's start script, the static
 * pages' own), instead of 'unsafe-inline' and 'unsafe-eval': no page has an inline handler, and nothing in the portal
 * runs a string as code. A link to javascript:, an inline handler or a script tag that reaches the page by any other way
 * does not run.
 *
 * The start script changes with every build, so the hashes are taken from this build's pages, after `vite build`.
 */
import { createHash } from 'crypto';
import { readFileSync, readdirSync, writeFileSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';

const INLINE_SCRIPT = /<script(?![^>]*\bsrc\s*=)[^>]*>([\s\S]*?)<\/script>/g;

/** The text of each inline script of `html`, as the browser hashes it. */
export function inlineScripts(html) {
	return [...html.matchAll(INLINE_SCRIPT)].map((match) => match[1]);
}

/** The CSP source that lets the inline script `text` run. */
export function scriptHash(text) {
	return `'sha256-${createHash('sha256').update(text, 'utf8').digest('base64')}'`;
}

/** `assets` (the .ic-assets.json5 text) with its one script-src naming 'self', `hashes` and blob:. */
export function withScriptHashes(assets, hashes) {
	const directive = /script-src [^;"]*;/g;
	const found = assets.match(directive) || [];
	if (found.length !== 1) throw new Error(`expected one script-src directive, found ${found.length}`);
	return assets.replace(directive, `script-src 'self' ${hashes.join(' ')} blob:;`);
}

function htmlFiles(dir) {
	return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
		const path = join(dir, entry.name);
		if (entry.isDirectory()) return htmlFiles(path);
		return entry.name.endsWith('.html') ? [path] : [];
	});
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
	const distDir = join(dirname(fileURLToPath(import.meta.url)), '..', 'dist');
	const hashes = [
		...new Set(htmlFiles(distDir).flatMap((file) => inlineScripts(readFileSync(file, 'utf8')).map(scriptHash))),
	].sort();
	const file = join(distDir, '.ic-assets.json5');
	writeFileSync(file, withScriptHashes(readFileSync(file, 'utf8'), hashes));
	console.log(`dist/.ic-assets.json5: script-src 'self' blob: and ${hashes.length} inline script hashes`);
}
