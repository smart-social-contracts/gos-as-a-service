import assert from 'node:assert/strict';
import test from 'node:test';
import { IDL } from '@icp-sdk/core/candid';
import { fetchCodexManifest, idlFactory } from './file-registry-client.js';

const UNIFIED = { id: 'syntropia', kind: 'codex', version: '1.2.0', dependencies: ['voting'] };
const LEGACY = { id: 'syntropia', version: '0.9.0', dependencies: { land: '1.0.0' } };

/** A file registry that holds ``ext`` under ext/ (or nothing) and ``legacy`` under codex/ (or nothing). */
function fileRegistry({ ext = null, legacy = null } = {}) {
  const calls = [];
  const actor = {
    calls,
    get_extension_manifest: async (args) => {
      calls.push(['get_extension_manifest', JSON.parse(args)]);
      return JSON.stringify(
        ext ? { ...ext, _version: ext.version, _namespace: `ext/syntropia/${ext.version}` } : { error: 'No versions found' },
      );
    },
    latest_version: async (args) => {
      calls.push(['latest_version', JSON.parse(args)]);
      return JSON.stringify(
        legacy ? { latest: legacy.version, namespace: `codex/syntropia/${legacy.version}` } : { error: 'No versions found' },
      );
    },
    get_file: async (args) => {
      calls.push(['get_file', JSON.parse(args)]);
      return JSON.stringify({ content_b64: btoa(JSON.stringify(legacy)) });
    },
    list_codices: async () => {
      calls.push(['list_codices']);
      return '[]';
    },
  };
  return actor;
}

async function fetchFrom(registry) {
  return fetchCodexManifest('aaaaa-aa', 'syntropia', { createActor: () => registry });
}

test('a unified codex is read as the one package, without the keys the registry adds', async () => {
  const registry = fileRegistry({ ext: UNIFIED, legacy: LEGACY });

  assert.deepEqual(await fetchFrom(registry), UNIFIED);
  assert.deepEqual(registry.calls, [['get_extension_manifest', { ext_id: 'syntropia', version: null }]]);
});

test('an extension that is not a codex falls back to the legacy codex', async () => {
  for (const ext of [{ ...UNIFIED, kind: 'extension' }, { id: 'syntropia', version: '1.0.0' }]) {
    const registry = fileRegistry({ ext, legacy: LEGACY });

    assert.deepEqual(await fetchFrom(registry), LEGACY);
    assert.deepEqual(registry.calls.map(([method]) => method), ['get_extension_manifest', 'latest_version', 'get_file']);
  }
});

test('a legacy codex is read from its own namespace', async () => {
  const registry = fileRegistry({ legacy: LEGACY });

  assert.deepEqual(await fetchFrom(registry), LEGACY);
  assert.deepEqual(registry.calls.slice(1), [
    ['latest_version', { category: 'codex', item_id: 'syntropia' }],
    ['get_file', { namespace: 'codex/syntropia/0.9.0', path: 'manifest.json' }],
  ]);
});

test('a codex the registry holds in neither form is null, and no listing is ever read', async () => {
  const registry = fileRegistry();

  assert.equal(await fetchFrom(registry), null);
  assert.deepEqual(registry.calls.map(([method]) => method), ['get_extension_manifest', 'latest_version']);
  const service = idlFactory({ IDL });
  const methods = Object.fromEntries(service._fields);
  assert.deepEqual(Object.keys(methods).sort(), ['get_extension_manifest', 'get_file', 'latest_version']);
  for (const name of ['get_extension_manifest', 'latest_version']) {
    assert.deepEqual(methods[name].annotations, ['query']);
    assert.equal(methods[name].argTypes.length, 1);
    assert.equal(methods[name].argTypes[0].name, 'text');
    assert.equal(methods[name].retTypes[0].name, 'text');
  }
});
