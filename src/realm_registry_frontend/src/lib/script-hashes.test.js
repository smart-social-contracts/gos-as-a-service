import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { inlineScripts, scriptHash, withScriptHashes } from '../../scripts/write-script-hashes.js';

const here = dirname(fileURLToPath(import.meta.url));
const assets = readFileSync(join(here, '../../static/.ic-assets.json5'), 'utf8');

test('the inline scripts of a page are read as the browser hashes them', () => {
	const html =
		'<script src="/canister_ids.js"></script>\n<script>\n\t{ start(); }\n</script>' +
		'<script type="module">import("/_app/x.js")</script><script async src="/a.js"></script>';
	assert.deepEqual(inlineScripts(html), ['\n\t{ start(); }\n', 'import("/_app/x.js")']);
	const expected = createHash('sha256').update('\n\t{ start(); }\n').digest('base64');
	assert.equal(scriptHash('\n\t{ start(); }\n'), `'sha256-${expected}'`);
});

test('the built portal runs its own scripts only: no unsafe-inline, no unsafe-eval', () => {
	const written = withScriptHashes(assets, ["'sha256-AAAA'", "'sha256-BBBB'"]);
	const policy = written.match(/"Content-Security-Policy": "([^"]+)"/)[1];
	const scriptSrc = policy.split(';').find((d) => d.startsWith('script-src '));
	assert.equal(scriptSrc, "script-src 'self' 'sha256-AAAA' 'sha256-BBBB' blob:");
	assert.doesNotMatch(policy, /unsafe-eval/);
	assert.doesNotMatch(scriptSrc, /unsafe-inline/);
	// Everything else stays as committed.
	assert.equal(written.replace(scriptSrc, ''), assets.replace(/script-src [^;"]*/, ''));
});
