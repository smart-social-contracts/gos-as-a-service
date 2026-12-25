// Browser-side, read-only client for the file_registry canister.

import { Actor, HttpAgent } from '@icp-sdk/core/agent';
import { IDL } from '@icp-sdk/core/candid';
import { Principal } from '@icp-sdk/core/principal';

export const idlFactory = ({ IDL: idl }) =>
  idl.Service({
    get_extension_manifest: idl.Func([idl.Text], [idl.Text], ['query']),
    latest_version: idl.Func([idl.Text], [idl.Text], ['query']),
    get_file: idl.Func([idl.Text], [idl.Text], ['query']),
  });

/** Read-only actor: queries need no signature, so skip the auth client. */
async function getQueryActor(canisterId) {
  const agent = new HttpAgent({});
  if (
    typeof window !== 'undefined' &&
    (window.location.hostname.includes('localhost') ||
      window.location.hostname.includes('127.0.0.1'))
  ) {
    try { await agent.fetchRootKey(); } catch (e) { /* local dev */ }
  }
  return Actor.createActor(idlFactory, {
    agent,
    canisterId: Principal.fromText(canisterId),
  });
}

/** The object a JSON text reply names, or null when it names an error or is no object. */
function jsonReply(raw) {
  const reply = JSON.parse(String(raw));
  return reply && typeof reply === 'object' && !Array.isArray(reply) && !reply.error ? reply : null;
}

/**
 * Fetch a codex package manifest from the file registry — the package that a
 * new realm will actually install, unlike the codices git repo which may be
 * ahead of (or behind) what is published. The one package is asked for: a
 * unified codex package (kind: codex, issue #244) under ext/, else a legacy one
 * under codex/.
 *
 * @param {string} canisterId file_registry canister id
 * @param {string} codexId lowercase package id (e.g. "syntropia")
 * @param {{ createActor?: (canisterId: string) => Promise<object> | object }} [options]
 * @returns {Promise<object|null>} parsed manifest.json, or null when unavailable
 */
export async function fetchCodexManifest(canisterId, codexId, { createActor = getQueryActor } = {}) {
  const actor = await createActor(canisterId);
  const unified = jsonReply(
    await actor.get_extension_manifest(JSON.stringify({ ext_id: codexId, version: null })),
  );
  if (unified?.kind === 'codex') {
    const manifest = { ...unified };
    delete manifest._version; // added by the registry, not the package's
    delete manifest._namespace;
    return manifest;
  }
  const latest = jsonReply(
    await actor.latest_version(JSON.stringify({ category: 'codex', item_id: codexId })),
  );
  if (!latest?.latest || !latest.namespace) return null;
  const resp = jsonReply(
    await actor.get_file(JSON.stringify({ namespace: latest.namespace, path: 'manifest.json' })),
  );
  if (!resp?.content_b64) return null;
  return JSON.parse(atob(resp.content_b64));
}
