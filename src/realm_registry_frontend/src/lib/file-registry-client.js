// Browser-side, read-only client for the file_registry canister.

import { Actor, HttpAgent } from '@icp-sdk/core/agent';
import { IDL } from '@icp-sdk/core/candid';
import { Principal } from '@icp-sdk/core/principal';

const fileRegistryIdlFactory = ({ IDL: idl }) =>
  idl.Service({
    list_codices: idl.Func([], [idl.Text], ['query']),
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
  return Actor.createActor(fileRegistryIdlFactory, {
    agent,
    canisterId: Principal.fromText(canisterId),
  });
}

/**
 * Fetch a codex package manifest from the file registry — the package that a
 * new realm will actually install, unlike the codices git repo which may be
 * ahead of (or behind) what is published.
 *
 * @param {string} canisterId file_registry canister id
 * @param {string} codexId lowercase package id (e.g. "syntropia")
 * @returns {Promise<object|null>} parsed manifest.json, or null when unavailable
 */
export async function fetchCodexManifest(canisterId, codexId) {
  const actor = await getQueryActor(canisterId);
  const listing = JSON.parse(String(await actor.list_codices()));
  const entry = Array.isArray(listing)
    ? listing.find((c) => c.codex_id === codexId)
    : null;
  if (!entry?.latest) return null;
  // Unified codex packages (kind: codex, issue #244) live under ext/;
  // legacy packages under codex/. list_codices tells us which.
  const prefix = entry.namespace_prefix || 'codex';
  const resp = JSON.parse(
    String(
      await actor.get_file(
        JSON.stringify({
          namespace: `${prefix}/${codexId}/${entry.latest}`,
          path: 'manifest.json',
        }),
      ),
    ),
  );
  if (resp?.error || !resp?.content_b64) return null;
  return JSON.parse(atob(resp.content_b64));
}
