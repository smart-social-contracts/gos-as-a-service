/**
 * The Activity panel's data: pages of the registry's activity feed (`list_activity`), grouped by day and worded in
 * the visitor's language. An entry is data (kind, realm, values, at); the words are the locale's `activity.*`.
 * An unlisted realm's entries (`unlisted_*`) name no realm, and their `at` is only the start of the registry's (UTC) day.
 */

import { formatTimeAgo } from './realm-utils.js';

export const PAGE_SIZE = 50;

/** The counts a day line can hold, in the order the panel says them. */
const COUNTS = ['realms', 'members', 'proposals', 'votes', 'tenders', 'departments'];

/** The kinds about unlisted realms: they say which day, never the time or the realm. */
const UNLISTED = new Set(['unlisted_created', 'unlisted_removed', 'unlisted_day']);

/** The day sums, and the group's summary each becomes. */
const SUMMARIES = { network_day: 'network', unlisted_day: 'unlisted' };

/** One page of the feed, newest first: `{ entries, next }`, `next` null on the last page. */
export async function fetchActivityPage(backend, fromId = 0, count = PAGE_SIZE) {
  const reply = JSON.parse(await backend.list_activity(BigInt(fromId || 0), BigInt(count)));
  if (!reply.success) throw new Error(reply.error || 'list_activity failed');
  return { entries: reply.entries || [], next: reply.next ?? null };
}

/** The entries read so far and the next page's: a page carries the network line of each day it shows, which an
 * earlier page may have carried already. */
export function addPage(entries, page) {
  const have = new Set(entries.map((entry) => entry.id));
  return [...entries, ...page.filter((entry) => !have.has(entry.id))];
}

/** The non-zero counts of a day line, in panel order: `[{ name, count }]`. */
export function countParts(values = {}) {
  return COUNTS.filter((name) => Number(values[name]) > 0).map((name) => ({ name, count: Number(values[name]) }));
}

function localDay(seconds) {
  const d = new Date(seconds * 1000);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

// The visitor's day an entry belongs to. One about unlisted realms goes under its own date, wherever the visitor is, and
// never past today: where it is still the evening before, the registry's day has begun already.
function entryDay(entry, today) {
  if (!UNLISTED.has(entry.kind)) return localDay(entry.at);
  const d = new Date(entry.at * 1000);
  const day = new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
  return day.getTime() > today ? new Date(today) : day;
}

/**
 * The entries grouped by the visitor's day, newest day first and newest entry first within a day. A day's network
 * line (`network_day`) becomes the group's `network` summary instead of an entry, and the unlisted realms' line
 * (`unlisted_day`) its `unlisted` summary.
 * `daysAgo` is 0 for today, 1 for yesterday.
 */
export function groupByDay(entries, now = Date.now()) {
  const today = localDay(now / 1000).getTime();
  const groups = new Map();
  const sorted = [...entries].sort((a, b) => b.at - a.at || b.id - a.id);
  for (const entry of sorted) {
    const day = entryDay(entry, today);
    const key = day.getTime();
    if (!groups.has(key)) {
      groups.set(key, {
        day,
        daysAgo: Math.round((today - key) / 86_400_000),
        network: null,
        unlisted: null,
        entries: [],
      });
    }
    const group = groups.get(key);
    const summary = SUMMARIES[entry.kind];
    if (summary) {
      group[summary] = mergeCounts(group[summary], entry.values);
    } else {
      group.entries.push(entry);
    }
  }
  // An unlisted realm's date can put its entry in a later group than an entry with a later time.
  return [...groups.values()].sort((a, b) => b.day - a.day);
}

// A visitor's day can hold two of the registry's (UTC) day lines of a kind.
function mergeCounts(a, b) {
  if (!a) return { ...b };
  const merged = { ...a };
  for (const [name, n] of Object.entries(b)) merged[name] = (merged[name] || 0) + n;
  return merged;
}

/** The heading of a day group: today, yesterday, or the date. */
export function dayLabel(group, t, locale) {
  if (group.daysAgo === 0) return t('activity.today');
  if (group.daysAgo === 1) return t('activity.yesterday');
  return group.day.toLocaleDateString(locale || 'en', { weekday: 'long', day: 'numeric', month: 'long' });
}

/** An entry's time: how long ago today; on an earlier day, whose heading names it, the clock time. None ('') for an
 * unlisted realm's, which only has its day. */
export function entryTime(entry, group, t, locale, now = Date.now()) {
  if (UNLISTED.has(entry.kind)) return '';
  if (group.daysAgo === 0) return formatTimeAgo(entry.at, t, locale, now);
  return new Date(entry.at * 1000).toLocaleTimeString(locale || 'en', { hour: 'numeric', minute: '2-digit' });
}

/** The counts of a day line as words: "3 new proposals · 41 votes". */
export function describeCounts(values, t) {
  return countParts(values)
    .map(({ name, count }) => t(`activity.counts.${name}`, { values: { count } }))
    .join(' · ');
}

/**
 * The entry as a sentence in the visitor's language: "València moved to Beta". `markName` wraps each realm name the
 * sentence holds (both names of a rename).
 */
export function describeEntry(entry, t, markName = (name) => name) {
  const v = entry.values || {};
  const realm = markName(entry.realm_name);
  switch (entry.kind) {
    case 'realm_day':
      return t('activity.kind.realm_day', { values: { realm, counts: describeCounts(v, t) } });
    case 'stage_changed':
      return t('activity.kind.stage_changed', {
        values: { realm, stage: t(`stages.${v.stage}.label`, { default: v.stage }) },
      });
    case 'realm_upgraded':
    case 'version_released':
      return t(`activity.kind.${entry.kind}`, { values: { realm, version: v.version } });
    case 'realm_renamed':
      return t('activity.kind.realm_renamed', { values: { previous: markName(v.previous), name: markName(v.name) } });
    case 'department_created':
    case 'department_removed':
      return t(`activity.kind.${entry.kind}`, { values: { realm, department: v.department } });
    case 'realm_listed':
    case 'realm_removed':
      return t(`activity.kind.${entry.kind}`, { values: { realm } });
    case 'unlisted_created':
    case 'unlisted_removed':
      return t(`activity.kind.${entry.kind}`, { values: { count: v.realms } });
    default:
      return '';
  }
}

// Set around each realm name while the sentence is worded, then split on: the name stays wherever the language puts
// it. A control character, so no translation holds it; it is taken out of everything the entry puts in the sentence
// (names, department, version, stage), or a value holding it would move the bold onto other words.
const NAME_MARK = '\u0001';

const unmarked = (value) => (typeof value === 'string' ? value.replaceAll(NAME_MARK, '') : value);

/**
 * The entry's sentence in parts, `[{ text, name }]`: `name` is true on a realm's name, which the panel sets in bold.
 */
export function entryParts(entry, t) {
  const values = Object.fromEntries(Object.entries(entry.values || {}).map(([key, value]) => [key, unmarked(value)]));
  const clean = { ...entry, realm_name: unmarked(entry.realm_name), values };
  const mark = (name) => NAME_MARK + String(name ?? '') + NAME_MARK;
  return describeEntry(clean, t, mark)
    .split(NAME_MARK)
    .map((text, i) => ({ text, name: i % 2 === 1 }))
    .filter((part) => part.text);
}

/** What an entry starts with: its realm's logo, the GOS mark for a release, which is about no one realm, or the crossed
 * out eye for an unlisted realm, which has no logo here. */
export function entryIcon(entry) {
  if (UNLISTED.has(entry.kind)) return 'unlisted';
  return entry.kind === 'version_released' ? 'gos' : 'realm';
}

/**
 * The realm whose logo an entry shows: the directory's realm with the entry's id (its logo, its name now), or, for one
 * the directory no longer shows, just the name the entry carries, which gives its first letter.
 */
export function entryRealm(entry, realmsById) {
  return realmsById.get(entry.realm_id) || { id: entry.realm_id, name: entry.realm_name };
}

/** Whether clicking the entry opens its realm: one the directory shows now. */
export function opensRealm(entry, realmsById) {
  return Boolean(entry.realm_id) && entry.kind !== 'realm_removed' && realmsById.has(entry.realm_id);
}
