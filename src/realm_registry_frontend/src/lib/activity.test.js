import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { get } from 'svelte/store';
import { addMessages, format, init, locale } from 'svelte-i18n';

import {
  addPage,
  countParts,
  dayLabel,
  describeCounts,
  describeEntry,
  entryTime,
  fetchActivityPage,
  groupByDay,
  opensRealm,
} from './activity.js';

const LOCALES = ['en', 'es', 'de', 'fr', 'it', 'zh-CN'];
const messages = Object.fromEntries(
  LOCALES.map((l) => [l, JSON.parse(readFileSync(new URL(`./i18n/locales/${l}.json`, import.meta.url), 'utf8'))]),
);
for (const l of LOCALES) addMessages(l, messages[l]);
init({ fallbackLocale: 'en', initialLocale: 'en' });

/** The portal's own formatter (svelte-i18n), in one language. */
async function wordsIn(l) {
  await locale.set(l);
  return get(format);
}

const NOON = new Date(2026, 11, 9, 12, 0, 0).getTime(); // 9 Dec 2026, 12:00 in the test's local time
const at = (daysBefore, hour) => new Date(2026, 11, 9 - daysBefore, hour, 0, 0).getTime() / 1000;

const entry = (id, kind, values = {}, when = at(0, 10), realm = 'València') => ({
  id,
  kind,
  realm_id: realm ? 'q5b2e-vqaaa-aaaas-qhbrq-cai' : '',
  realm_name: realm || '',
  at: when,
  values,
});

test('a page of the feed is read from the registry, newest first, with its cursor', async () => {
  const calls = [];
  const backend = {
    list_activity: async (fromId, count) => {
      calls.push([fromId, count]);
      return JSON.stringify({ success: true, entries: [entry(7, 'realm_listed')], next: 6 });
    },
  };

  const page = await fetchActivityPage(backend);

  assert.deepEqual(calls, [[0n, 50n]]);
  assert.equal(page.next, 6);
  assert.equal(page.entries[0].kind, 'realm_listed');
  const last = await fetchActivityPage({ list_activity: async () => '{"success":true,"entries":[],"next":null}' }, 6);
  assert.equal(last.next, null);
  await assert.rejects(fetchActivityPage({ list_activity: async () => '{"success":false,"error":"no"}' }));
});

test('entries are grouped by day, newest first, with the network line as the day summary', () => {
  const groups = groupByDay(
    [
      entry(1, 'realm_listed', {}, at(1, 9)),
      entry(2, 'network_day', { realms: 1 }, at(1, 9), ''),
      entry(3, 'stage_changed', { stage: 'beta', previous: 'alpha' }, at(0, 8)),
      entry(4, 'realm_day', { votes: 3 }, at(0, 11)),
      entry(5, 'department_created', { department: 'Housing' }, at(0, 9)),
      entry(6, 'realm_upgraded', { version: '0.9.2', previous: '0.9.1' }, at(5, 9)),
    ],
    NOON,
  );

  assert.deepEqual(
    groups.map((g) => [g.daysAgo, g.network, g.entries.map((e) => e.id)]),
    [
      [0, null, [4, 5, 3]],
      [1, { realms: 1 }, [1]],
      [5, null, [6]],
    ],
  );
});

test('two network lines in one local day are added up', () => {
  const [day] = groupByDay(
    [entry(1, 'network_day', { votes: 2 }, at(0, 1), ''), entry(2, 'network_day', { votes: 3, members: 1 }, at(0, 9), '')],
    NOON,
  );
  assert.deepEqual(day.network, { votes: 5, members: 1 });
});

test('a network line two pages carry is counted once', () => {
  const line = entry(9, 'network_day', { proposals: 3 }, at(0, 11), null);
  const first = [entry(12, 'realm_listed', {}, at(0, 12)), line];
  const second = [entry(10, 'stage_changed', {}, at(0, 10)), line, entry(8, 'realm_listed', {}, at(0, 9))];
  const entries = addPage(first, second);
  assert.deepEqual(entries.map((e) => e.id), [12, 9, 10, 8]);
  assert.deepEqual(groupByDay(entries, NOON)[0].network, { proposals: 3 });
});

test('a day is today, yesterday or its date', async () => {
  const t = await wordsIn('en');
  const [today, yesterday, older] = groupByDay(
    [entry(1, 'realm_listed', {}, at(0, 9)), entry(2, 'realm_listed', {}, at(1, 9)), entry(3, 'realm_listed', {}, at(3, 9))],
    NOON,
  );
  assert.equal(dayLabel(today, t, 'en'), 'Today');
  assert.equal(dayLabel(yesterday, t, 'en'), 'Yesterday');
  assert.equal(dayLabel(older, t, 'en'), 'Sunday, December 6');
});

test('an entry says how long ago today, and its clock time on an earlier day', async () => {
  const t = await wordsIn('en');
  const [today, monday] = groupByDay([entry(1, 'realm_listed', {}, at(0, 10)), entry(2, 'realm_listed', {}, at(2, 14))], NOON);
  assert.equal(entryTime(today.entries[0], today, t, 'en', NOON), '2h ago');
  assert.match(entryTime(monday.entries[0], monday, t, 'en', NOON), /^2:00\sPM$/);
  assert.equal(entryTime(monday.entries[0], monday, t, 'de', NOON), '14:00');
});

test('a day line names only the counts that grew, in a fixed order', async () => {
  assert.deepEqual(countParts({ votes: 41, proposals: 0, members: 6, tenders: 1 }), [
    { name: 'members', count: 6 },
    { name: 'votes', count: 41 },
    { name: 'tenders', count: 1 },
  ]);
  const t = await wordsIn('en');
  assert.equal(describeCounts({ proposals: 1, votes: 41 }, t), '1 new proposal · 41 votes');
});

test('each kind of entry is a sentence', async () => {
  const t = await wordsIn('en');
  const say = (kind, values, realm) => describeEntry(entry(1, kind, values, at(0, 9), realm), t);

  assert.equal(say('realm_listed', {}), 'València joined the directory');
  assert.equal(say('realm_removed', {}), 'València left the directory');
  assert.equal(say('version_released', { version: '0.9.2' }, null), 'Realms GOS 0.9.2 released');
  assert.equal(say('realm_upgraded', { version: '0.9.2' }), 'València upgraded to 0.9.2');
  assert.equal(say('stage_changed', { stage: 'beta' }), 'València moved to Beta');
  assert.equal(say('stage_changed', { stage: 'production' }), 'València moved to Live');
  assert.equal(say('realm_renamed', { name: 'València Nord', previous: 'València' }), 'València is now called València Nord');
  assert.equal(say('department_created', { department: 'Housing' }), 'València created the Housing department');
  assert.equal(say('department_removed', { department: 'Housing' }), 'València closed the Housing department');
  assert.equal(say('realm_day', { members: 6, proposals: 2 }), 'València: 6 new members · 2 new proposals');
});

test('every language words every kind and count', async () => {
  const kinds = Object.keys(messages.en.activity.kind);
  const values = { version: '0.9.2', stage: 'beta', name: 'B', previous: 'A', department: 'D', members: 1, votes: 2 };
  for (const l of LOCALES) {
    assert.deepEqual(Object.keys(messages[l].activity), Object.keys(messages.en.activity), l);
    assert.deepEqual(Object.keys(messages[l].activity.kind), kinds, l);
    assert.deepEqual(Object.keys(messages[l].activity.counts), Object.keys(messages.en.activity.counts), l);
    const t = await wordsIn(l);
    for (const kind of kinds) {
      const sentence = describeEntry(entry(1, kind, values), t);
      assert.ok(sentence && !sentence.includes('{') && !sentence.includes('activity.'), `${l} ${kind}: ${sentence}`);
    }
    for (const name of Object.keys(messages.en.activity.counts)) {
      for (const count of [1, 2]) {
        const words = t(`activity.counts.${name}`, { values: { count } });
        assert.ok(words.includes(String(count)) && !words.includes('{'), `${l} ${name} ${count}: ${words}`);
      }
    }
  }
  await locale.set('en');
});

test('an entry opens its realm only while the directory shows it', () => {
  const shown = new Set(['q5b2e-vqaaa-aaaas-qhbrq-cai']);
  assert.equal(opensRealm(entry(1, 'stage_changed'), shown), true);
  assert.equal(opensRealm(entry(1, 'stage_changed'), new Set()), false);
  assert.equal(opensRealm(entry(1, 'realm_removed'), shown), false);
  assert.equal(opensRealm(entry(1, 'version_released', {}, at(0, 9), null), shown), false);
});
