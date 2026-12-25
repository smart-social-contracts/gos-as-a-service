#!/usr/bin/env node
/**
 * postbuild: dist/.ic-assets.json5's connect-src names the card payment and deploy services only when this build names
 * them (VITE_BILLING_SERVICE_URL and VITE_DEPLOY_SERVICE_URL, else gaas-env's services), resolved as config.js resolves
 * them. The portal has no such host of its own: with none configured it calls none, and its CSP names none.
 */
import dotenv from 'dotenv';
import { readFileSync, writeFileSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';
import { loadEnv } from 'vite';

import { resolveBillingServiceUrl, resolveDeployServiceUrl } from '../src/lib/config-resolvers.js';
import { loadGaasEnv } from './gaas-env.js';

/** The origins of the services `viteEnv` and `gaasEnv` name, sorted, once each; a malformed address throws. */
export function serviceOrigins(viteEnv, gaasEnv) {
	const urls = [resolveBillingServiceUrl(viteEnv, gaasEnv), resolveDeployServiceUrl(viteEnv, gaasEnv)];
	return [...new Set(urls.filter(Boolean).map((url) => new URL(url).origin))].sort();
}

/** `assets` (the .ic-assets.json5 text) with `origins` added to its one connect-src. */
export function withConnectOrigins(assets, origins) {
	const directive = /connect-src [^;"]*/g;
	const found = assets.match(directive) || [];
	if (found.length !== 1) throw new Error(`expected one connect-src directive, found ${found.length}`);
	if (!origins.length) return assets;
	return assets.replace(directive, (current) => `${current} ${origins.join(' ')}`);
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
	const file = join(frontendDir, 'dist', '.ic-assets.json5');
	writeFileSync(file, withConnectOrigins(readFileSync(file, 'utf8'), origins));
	console.log(`dist/.ic-assets.json5: connect-src names ${origins.length ? origins.join(', ') : 'no service of this build'}`);
}
