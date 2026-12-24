/**
 * The small markdown subset of assistant answers (ported from llm_chat), read into pieces that
 * `AssistantMarkdown.svelte` draws. Nothing here is HTML: everything the model writes reaches the page as
 * text, and a link keeps its target only when that target is an `https:` address.
 *
 * An answer is a list of blocks, in the order the page shows them:
 *   { type: 'break' }                         a line break (two for a blank line)
 *   { type: 'pre', text }                     a ``` fenced block, shown as written
 *   { type: 'h1' | 'h2' | 'h3', spans }       a line that starts with #, ## or ###
 *   { type: 'li' | 'li-num', spans }          a line that starts with "- " or "1. "
 *   { type: 'line', spans }                   any other line
 * and spans are { type: 'text' | 'code', text } or { type: 'strong' | 'em', spans } or
 * { type: 'link', href, spans }.
 */

const FENCE = /```([^`]*?)```/g;

/**
 * At one position, the first alternative wins: code, then a link, then bold, then italics. A link's words hold no
 * square bracket, and its address no space and at most one pair of round brackets (as Wikipedia's do): a link
 * that does not close is given up at the next bracket, so the time to read a line grows with its length.
 */
const INLINE = /`([^`]+)`|\[([^[\]]+)\]\(((?:[^()\s]|\([^()\s]*\))+)\)|\*\*(.+?)\*\*|\*(.+?)\*/g;

const LINE_KINDS = [
  [/^### (.+)$/, 'h3'],
  [/^## (.+)$/, 'h2'],
  [/^# (.+)$/, 'h1'],
  [/^- (.+)$/, 'li'],
  [/^\d+\. (.+)$/, 'li-num'],
];

const BREAK = Object.freeze({ type: 'break' });

/**
 * @param {string} text
 * @returns {Array<object>} the blocks described above
 */
export function parseAssistantMarkdown(text) {
  if (!text) return [];
  const blocks = [];
  let last = 0;
  for (const fence of text.matchAll(FENCE)) {
    blocks.push(...textBlocks(text.slice(last, fence.index), last === 0));
    blocks.push({ type: 'pre', text: fence[1] });
    last = fence.index + fence[0].length;
  }
  blocks.push(...textBlocks(text.slice(last), last === 0));
  return blocks;
}

/**
 * The href for a link target, or null when it is not an `https:` address. Relative and other schemes
 * (`javascript:`, `data:`, `http:` …) are refused: the answer then shows the link's words alone.
 * @param {string} target
 * @returns {string | null}
 */
export function httpsHref(target) {
  try {
    const url = new URL(target);
    return url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

/** A stretch of text between code fences; its first line starts a line only at the start of the answer. */
function textBlocks(part, startsLine) {
  const blocks = [];
  // Even indexes are lines, odd ones the newlines between them.
  part.split(/(\n+)/).forEach((piece, i) => {
    if (i % 2 === 1) {
      blocks.push(BREAK);
      if (piece.length > 1) blocks.push(BREAK);
    } else if (piece) {
      blocks.push(lineBlock(piece, startsLine || i > 0));
    }
  });
  return blocks;
}

function lineBlock(line, startsLine) {
  if (startsLine) {
    for (const [pattern, type] of LINE_KINDS) {
      const match = line.match(pattern);
      if (match) return { type, spans: inlineSpans(match[1]) };
    }
  }
  return { type: 'line', spans: inlineSpans(line) };
}

function inlineSpans(text) {
  const spans = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    if (match.index > last) spans.push({ type: 'text', text: text.slice(last, match.index) });
    const [, code, label, target, strong, em] = match;
    if (code !== undefined) {
      spans.push({ type: 'code', text: code });
    } else if (label !== undefined) {
      const href = httpsHref(target);
      if (href) spans.push({ type: 'link', href, spans: inlineSpans(label) });
      else spans.push(...inlineSpans(label));
    } else if (strong !== undefined) {
      spans.push({ type: 'strong', spans: inlineSpans(strong) });
    } else {
      spans.push({ type: 'em', spans: inlineSpans(em) });
    }
    last = match.index + match[0].length;
  }
  if (last < text.length) spans.push({ type: 'text', text: text.slice(last) });
  return spans;
}
