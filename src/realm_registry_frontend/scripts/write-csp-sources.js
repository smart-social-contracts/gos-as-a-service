#!/usr/bin/env node
/**
 * postbuild: complete dist/.ic-assets.json5's Content-Security-Policy for this build.
 *   - connect-src gets the origin of the card payment and deploy services the build names (VITE_BILLING_SERVICE_URL
 *     and VITE_DEPLOY_SERVICE_URL, else gaas-env's services), resolved as config.js resolves them. The portal has no
 *     such host of its own: with none configured it calls none, and its CSP names none.
 *   - A test build (GAAS_BUILD_VARIANT=test, the build local stacks run: AGENTS.md, "Build variants") also reaches
 *     this machine's replica and its Internet Identity over http (LOCAL_SOURCES). A production build names no
 *     localhost.
 */
import dotenv from 'dotenv';
import { readFileSync, writeFileSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';
import { loadEnv } from 'vite';

import { resolveBillingServiceUrl, resolveDeployServiceUrl } from '../src/lib/config-resolvers.js';
import { resolveBuildVariant } from './build-variant.js';
import { loadGaasEnv } from './gaas-env.js';

/** What a test build adds, per directive, for this machine's replica and Internet Identity. */
export const LOCAL_SOURCES = {
	'connect-src': ['http://localhost:*', 'http://*.localhost:*'],
	'img-src': ['http://*.localhost:*'],
	'frame-src': ['http://*.localhost:*'],
};

/** The origins of the services `viteEnv` and `gaasEnv` name, sorted, once each; a malformed address throws. */
export function serviceOrigins(viteEnv, gaasEnv) {
	const urls = [resolveBillingServiceUrl(viteEnv, gaasEnv), resolveDeployServiceUrl(viteEnv, gaasEnv)];
	return [...new Set(urls.filter(Boolean).map((url) => new URL(url).origin))].sort();
}

/** The sources a build of `variant` adds to each directive, with the service `origins`. */
export function cspAdditions(origins, variant) {
	const local = (name) => (variant === 'test' ? LOCAL_SOURCES[name] : []);
	return {
		'connect-src': [...origins, ...local('connect-src')],
		'img-src': local('img-src'),
		'frame-src': local('frame-src'),
	};
}

/** `assets` (the .ic-assets.json5 text) with `additions` ({directive: [sources]}) added to its one of each. */
export function withSources(assets, additions) {
	let completed = assets;
	for (const [name, sources] of Object.entries(additions)) {
		const directive = new RegExp(`(?<=[;"])${name} [^;"]*`, 'g');
		const found = completed.match(directive) || [];
		if (found.length !== 1) throw new Error(`expected one ${name} directive, found ${found.length}`);
		if (sources.length) completed = completed.replace(directive, (current) => `${current} ${sources.join(' ')}`);
	}
	return completed;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
	const frontendDir = join(dirname(fileURLToPath(import.meta.url)), '..');
	const repoRoot = join(frontendDir, '..', '..');
	dotenv.config({ path: join(repoRoot, '.env') }); // as vite.config.js does
	let gaasEnv = null;
	try {
		gaasEnv = loadGaasEnv(repoRoot);
	} catch (e) {
		console.warn(e.message);
	}
	const origins = serviceOrigins(loadEnv('production', frontendDir, 'VITE_'), gaasEnv || undefined);
	const variant = resolveBuildVariant(process.env);
	const file = join(frontendDir, 'dist', '.ic-assets.json5');
	writeFileSync(file, withSources(readFileSync(file, 'utf8'), cspAdditions(origins, variant)));
	const named = [...origins, ...(variant === 'test' ? ['this machine (localhost)'] : [])];
	console.log(`dist/.ic-assets.json5: a ${variant} build; its CSP adds ${named.length ? named.join(', ') : 'nothing'}`);
}
