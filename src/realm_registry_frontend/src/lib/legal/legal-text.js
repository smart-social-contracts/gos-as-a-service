/**
 * The platform's legal texts. None is in this code: a registry controller sets them (`set_terms`, `set_privacy`,
 * `set_signin_screen`, `set_join_screen`: docs/OPERATIONS.md), and the registry gives each one ready to draw.
 *
 * @typedef {{ text: string, bold?: boolean, href?: string }} Run
 * @typedef {{ kind: 'title' | 'heading' | 'button', text: string } | { kind: 'text' | 'box', runs: Run[] }} Block
 * @typedef {{ blocks: Block[], version: number, versions: number[], failed: boolean, missing: boolean }} LegalText
 *   `version`: 0 when none was set. `versions`: the second each version was set at, from version 1. `failed`: the registry
 *   did not answer. `missing`: this is the latest, not the version asked for.
 */

/** @param {number} seconds since 1970 */
export const dayOf = (seconds) => new Date(seconds * 1000).toISOString().slice(0, 10);

/**
 * @param {(args: string) => Promise<string>} ask the registry's `get_legal_text`
 * @param {'terms' | 'privacy' | 'signin'} doc
 * @param {string | null} [version] the version the address asks for, from 1; the latest when there is none
 * @param {number} [timeoutMs] how long the registry has to answer
 * @returns {Promise<LegalText>}
 */
export async function loadLegalText(ask, doc, version = null, timeoutMs = 10_000) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error('no answer in time')), timeoutMs);
  });
  const read = async (args) => {
    const reply = JSON.parse(await ask(JSON.stringify({ doc, ...args })));
    if (!reply.success) throw new Error(reply.error);
    return reply;
  };
  const none = { blocks: [], version: 0, versions: [], failed: false, missing: false };
  try {
    const wanted = /^[1-9]\d{0,5}$/.test(version ?? '') ? Number(version) : null;
    const asked = wanted === null ? read({}) : read({ version: wanted }).catch(() => read({}));
    const { blocks, version: shown, versions } = await Promise.race([asked, late]);
    return { ...none, blocks, version: shown, versions, missing: version !== null && shown !== wanted };
  } catch (error) {
    // A registry of an earlier release than the portal: nobody can have set a text there.
    if (String(error?.message ?? error).includes('has no query method')) return none;
    console.warn(`[legal] ${doc} not read from the registry:`, error);
    return { ...none, failed: true };
  } finally {
    clearTimeout(timer);
  }
}
