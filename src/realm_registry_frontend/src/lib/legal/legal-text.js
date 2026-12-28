/**
 * The Terms of Use and the Privacy Policy as plain text: the first line is `# ` and the title, a line that starts with
 * `## ` is a heading, one with `> ` a notice shown under the title, any other a paragraph. The portal's own are terms.md
 * and privacy.md, here; a registry controller replaces one without a new portal build (`set_terms`, `set_privacy`:
 * docs/OPERATIONS.md).
 *
 * @typedef {{ heading: string, paragraphs: string[] }} Section
 * @typedef {{ title: string, alphaNotice: string, sections: Section[], lastUpdated?: string }} LegalText
 */

/** @param {string} source @returns {LegalText} */
export function parseLegalText(source) {
  const text = { title: '', alphaNotice: '', sections: [] };
  for (const line of source.split('\n').map((l) => l.trim()).filter(Boolean)) {
    if (line.startsWith('## ')) text.sections.push({ heading: line.slice(3).trim(), paragraphs: [] });
    else if (line.startsWith('# ')) text.title = line.slice(2).trim();
    else if (line.startsWith('> ')) text.alphaNotice = [text.alphaNotice, line.slice(2).trim()].filter(Boolean).join(' ');
    else {
      if (!text.sections.length) text.sections.push({ heading: '', paragraphs: [] });
      text.sections.at(-1).paragraphs.push(line);
    }
  }
  return text;
}

/** @param {number} seconds since 1970 */
export const dayOf = (seconds) => new Date(seconds * 1000).toISOString().slice(0, 10);

/**
 * The text a page shows: the one a controller set, else the portal's own.
 *
 * @param {(args: string) => Promise<string>} ask the registry's `get_legal_text`
 * @param {'terms' | 'privacy'} doc
 * @param {LegalText} own the portal's own text
 * @param {string | null} [version] the version the address asks for, from 1; the latest when there is none
 * @param {number} [timeoutMs] how long the registry has to answer
 * @returns {Promise<{ text: LegalText, version: number, versions: number[], failed: boolean, missing: boolean }>}
 *   `version`: 0 is the portal's own. `versions`: the second each version was set at, from version 1. `failed`: the registry
 *   did not answer, so a newer text may exist. `missing`: this is the latest, not the version asked for.
 */
export async function loadLegalText(ask, doc, own, version = null, timeoutMs = 10_000) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error('no answer in time')), timeoutMs);
  });
  const read = async (args) => {
    const reply = JSON.parse(await ask(JSON.stringify({ doc, ...args })));
    if (!reply.success) throw new Error(reply.error);
    return reply;
  };
  try {
    const wanted = /^[1-9]\d{0,5}$/.test(version ?? '') ? Number(version) : null;
    const asked = wanted === null ? read({}) : read({ version: wanted }).catch(() => read({}));
    const reply = await Promise.race([asked, late]);
    const text = reply.version
      ? { ...parseLegalText(reply.text), lastUpdated: dayOf(reply.versions[reply.version - 1]) }
      : own;
    return { text, version: reply.version, versions: reply.versions, failed: false, missing: version !== null && reply.version !== wanted };
  } catch (error) {
    // A registry of an earlier release than the portal: nobody can have set a text there.
    if (String(error?.message ?? error).includes('has no query method')) {
      return { text: own, version: 0, versions: [], failed: false, missing: version !== null };
    }
    console.warn(`[legal] ${doc} not read from the registry:`, error);
    return { text: own, version: 0, versions: [], failed: true, missing: false };
  } finally {
    clearTimeout(timer);
  }
}
