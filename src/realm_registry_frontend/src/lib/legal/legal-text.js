/**
 * The platform's legal texts. None is in this code: a registry controller sets them (`set_terms`, `set_privacy`,
 * `set_signin_screen`: docs/OPERATIONS.md), and the registry gives each one ready to draw.
 *
 * @typedef {{ text: string, bold?: boolean, href?: string }} Run
 * @typedef {{ kind: 'title' | 'heading' | 'button', text: string } | { kind: 'text' | 'box', runs: Run[] }} Block
 * @typedef {{ blocks: Block[], changes: { set_at: number, sha256: string }[], failed: boolean }} LegalText
 *   `blocks`: [] when none was set. `changes`: the second of each change and the SHA-256 of the text from then on, the oldest
 *   first. `failed`: the registry did not answer.
 */

/** @param {number} seconds since 1970 */
export const dayOf = (seconds) => new Date(seconds * 1000).toISOString().slice(0, 10);

/**
 * @param {(args: string) => Promise<string>} ask the registry's `get_legal_text`
 * @param {'terms' | 'privacy' | 'signin'} doc
 * @param {number} [timeoutMs] how long the registry has to answer
 * @returns {Promise<LegalText>}
 */
export async function loadLegalText(ask, doc, timeoutMs = 10_000) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error('no answer in time')), timeoutMs);
  });
  const none = { blocks: [], changes: [], failed: false };
  try {
    const { success, error, blocks, changes } = JSON.parse(await Promise.race([ask(JSON.stringify({ doc })), late]));
    if (!success) throw new Error(error);
    return { ...none, blocks, changes };
  } catch (error) {
    // A registry of an earlier release than the portal: nobody can have set a text there.
    if (String(error?.message ?? error).includes('has no query method')) return none;
    console.warn(`[legal] ${doc} not read from the registry:`, error);
    return { ...none, failed: true };
  } finally {
    clearTimeout(timer);
  }
}
