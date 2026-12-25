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
  entryIcon,
  entryParts,
  entryRealm,
  entryTime,
  fetchActivityPage,
  groupByDay,
  opensRealm,
} from './activity.js';
import { HOST_SPLASH_MARK_PATH, realmInitial, resolvedRealmLogoUrl } from './realm-utils.js';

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

/** Run `check` as a visitor in `zone`. */
function inZone(zone, check) {
  const before = process.env.TZ;
  process.env.TZ = zone;
  try {
    check();
  } finally {
    if (before === undefined) delete process.env.TZ;
    else process.env.TZ = before;
  }
}

const utc = (...args) => Date.UTC(...args) / 1000;

test("the unlisted realms' line is a summary of its own, and their entries name no realm", async () => {
  const today = utc(2026, 11, 9);
  const [day] = groupByDay(
    [
      entry(1, 'unlisted_created', { realms: 3 }, today, null),
      entry(2, 'unlisted_day', { proposals: 3, votes: 12, departments: 1 }, today, null),
      entry(3, 'network_day', { votes: 5 }, at(0, 10), null),
      entry(4, 'unlisted_removed', { realms: 1 }, today, null),
    ],
    NOON,
  );

  assert.deepEqual(day.network, { votes: 5 });
  assert.deepEqual(day.unlisted, { proposals: 3, votes: 12, departments: 1 });
  const t = await wordsIn('en');
  assert.equal(
    t('activity.unlisted', { values: { counts: describeCounts(day.unlisted, t) } }),
    'Unlisted realms: 3 new proposals · 12 votes · 1 new department',
  );
  assert.deepEqual(
    day.entries.map((e) => [describeEntry(e, t), entryIcon(e), entryTime(e, day, t, 'en', NOON), opensRealm(e, new Map())]),
    [
      ['An unlisted realm was removed', 'unlisted', '', false],
      ['3 new unlisted realms were created', 'unlisted', '', false],
    ],
  );
});

test('unlisted realms created and removed are counted in every language, and one alone is said as one', async () => {
  for (const l of LOCALES) {
    const t = await wordsIn(l);
    for (const kind of ['unlisted_created', 'unlisted_removed']) {
      const [one, many] = [1, 12].map((realms) => describeEntry(entry(1, kind, { realms }, at(0, 9), null), t));
      assert.match(many, /12/, `${l} ${kind}`);
      assert.notEqual(one, many, `${l} ${kind}`);
      assert.doesNotMatch(one + many, /[{}#]|plural|undefined/, `${l} ${kind}`);
      if (l !== 'zh-CN') assert.doesNotMatch(one, /\d/, `${l} ${kind}`);
    }
  }
  const t = await wordsIn('en');
  assert.equal(describeEntry(entry(1, 'unlisted_created', { realms: 1 }, at(0, 9), null), t), 'A new unlisted realm was created');
});

test("an unlisted realm's entry goes under its own date wherever the visitor is, never past today", () => {
  const created = entry(1, 'unlisted_created', {}, utc(2026, 11, 8), null);
  for (const zone of ['America/Los_Angeles', 'UTC', 'Asia/Tokyo']) {
    inZone(zone, () => {
      const [group] = groupByDay([created], new Date(2026, 11, 9, 12).getTime());
      assert.deepEqual([group.day.getDate(), group.daysAgo], [8, 1], zone);
    });
  }
  inZone('America/Los_Angeles', () => {
    // 8 Dec, 17:00 there: the registry is in 9 Dec already, and its lines of both days are the visitor's today.
    const lines = [
      entry(2, 'unlisted_day', { votes: 1 }, utc(2026, 11, 9), null),
      entry(1, 'unlisted_day', { votes: 2 }, utc(2026, 11, 8), null),
    ];
    const groups = groupByDay(lines, utc(2026, 11, 9, 1) * 1000);
    assert.deepEqual(groups.map((g) => [g.daysAgo, g.unlisted]), [[0, { votes: 3 }]]);
  });
});

test('the days stay newest first when an unlisted entry is dated after a later entry', () => {
  inZone('America/Los_Angeles', () => {
    const groups = groupByDay(
      [
        entry(2, 'realm_listed', {}, utc(2026, 11, 8, 2)), // 7 Dec, 18:00 there
        entry(1, 'unlisted_created', {}, utc(2026, 11, 8), null), // 8 Dec
      ],
      utc(2026, 11, 9, 20) * 1000,
    );
    assert.deepEqual(groups.map((g) => [g.daysAgo, g.entries.map((e) => e.id)]), [[1, [1]], [2, [2]]]);
  });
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
    assert.ok(t('activity.unlisted', { values: { counts: 'X' } }).endsWith('X'), l);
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
  const shown = new Map([['q5b2e-vqaaa-aaaas-qhbrq-cai', { id: 'q5b2e-vqaaa-aaaas-qhbrq-cai', name: 'València' }]]);
  assert.equal(opensRealm(entry(1, 'stage_changed'), shown), true);
  assert.equal(opensRealm(entry(1, 'stage_changed'), new Map()), false);
  assert.equal(opensRealm(entry(1, 'realm_removed'), shown), false);
  assert.equal(opensRealm(entry(1, 'version_released', {}, at(0, 9), null), shown), false);
});

const NORTH = 'aaaaa-aaaaa-aaaaa-aaaaa-cai';
const LAKE = 'bbbbb-bbbbb-bbbbb-bbbbb-cai';
const directory = new Map([
  [NORTH, { id: NORTH, name: 'Northbridge', logo: 'https://north.example/logo.png' }],
  [LAKE, { id: LAKE, name: 'Lakeside Commons', frontend_canister_id: 'ccccc-cc' }],
]);
const about = (realmId, realmName, kind = 'stage_changed') => ({ ...entry(1, kind, { stage: 'beta' }), realm_id: realmId, realm_name: realmName });

test('an entry shows the logo of the realm with its id', () => {
  assert.equal(resolvedRealmLogoUrl(entryRealm(about(NORTH, 'Northbridge'), directory)), 'https://north.example/logo.png');
  assert.equal(resolvedRealmLogoUrl(entryRealm(about(LAKE, 'Lakeside Commons'), directory)), 'https://ccccc-cc.icp0.io/custom/logo.png');
  // An entry from before a rename carries the old name; the id still finds the realm, and its logo.
  const renamed = entryRealm(about(LAKE, 'Lakeside'), directory);
  assert.equal(renamed, directory.get(LAKE));
  assert.equal(realmInitial(renamed.name), 'L');
});

test('a realm the directory does not show has the first letter of the name the entry carries', () => {
  for (const gone of [about('ddddd-dd', 'eastwick', 'realm_removed'), about('ddddd-dd', 'eastwick')]) {
    const realm = entryRealm(gone, directory);
    assert.equal(resolvedRealmLogoUrl(realm), null);
    assert.equal(realmInitial(realm.name), 'E');
  }
  assert.equal(realmInitial(entryRealm(about('ddddd-dd', ''), directory).name), '?');
});

test("a realm's name is set apart in its sentence, wherever the language puts it", async () => {
  const t = await wordsIn('en');
  const parts = (kind, values, realm) => entryParts(entry(1, kind, values, at(0, 9), realm), t);

  assert.deepEqual(parts('department_created', { department: 'Health' }, 'Northbridge'), [
    { text: 'Northbridge', name: true },
    { text: ' created the Health department', name: false },
  ]);
  assert.deepEqual(parts('realm_renamed', { previous: 'Lakeside', name: 'Lakeside Commons' }, 'Lakeside Commons'), [
    { text: 'Lakeside', name: true },
    { text: ' is now called ', name: false },
    { text: 'Lakeside Commons', name: true },
  ]);
  assert.deepEqual(parts('version_released', { version: 'v0.8.1' }, null), [{ text: 'Realms GOS v0.8.1 released', name: false }]);
  // A name holding the mark itself is still one name.
  assert.deepEqual(parts('realm_listed', {}, 'Odd\u0001Name').filter((p) => p.name), [{ text: 'OddName', name: true }]);

  // A language that puts the name last keeps it there.
  const last = (key, { values }) => `Abteilung ${values.department} gegründet von ${values.realm}`;
  assert.deepEqual(entryParts(entry(1, 'department_created', { department: 'Gesundheit' }, at(0, 9), 'Nordbrück'), last), [
    { text: 'Abteilung Gesundheit gegründet von ', name: false },
    { text: 'Nordbrück', name: true },
  ]);

  // Every language: the parts are the whole sentence, and the realm's name is the one bold part.
  const values = {
    version: '0.9.2', stage: 'beta', name: 'València Nord', previous: 'València', department: 'D', votes: 2, realms: 2,
  };
  for (const l of LOCALES) {
    const words = await wordsIn(l);
    for (const kind of Object.keys(messages.en.activity.kind)) {
      const one = entry(1, kind, values, at(0, 9), kind === 'version_released' ? null : 'València');
      const split = entryParts(one, words);
      assert.equal(split.map((p) => p.text).join(''), describeEntry(one, words), `${l} ${kind}`);
      const names = split.filter((p) => p.name).map((p) => p.text);
      const expected =
        { version_released: [], unlisted_created: [], unlisted_removed: [], realm_renamed: ['València', 'València Nord'] }[kind] ??
        ['València'];
      assert.deepEqual(names, expected, `${l} ${kind}`);
    }
  }
  await locale.set('en');
});

test('a department, version or stage holding the mark moves the bold onto no other words', async () => {
  const t = await wordsIn('en');
  const parts = (kind, values, realm) => entryParts(entry(1, kind, values, at(0, 9), realm), t);

  assert.deepEqual(parts('department_created', { department: 'Health\u0001Care' }, 'Northbridge'), [
    { text: 'Northbridge', name: true },
    { text: ' created the HealthCare department', name: false },
  ]);
  assert.deepEqual(parts('version_released', { version: 'v0.8.\u00011' }, null), [{ text: 'Realms GOS v0.8.1 released', name: false }]);
  assert.deepEqual(parts('realm_upgraded', { version: '0.9\u0001.2' }, 'Northbridge').filter((p) => p.name), [
    { text: 'Northbridge', name: true },
  ]);
  // A stage the portal has no word for is shown as the registry gives it.
  assert.deepEqual(parts('stage_changed', { stage: 'gam\u0001ma' }, 'Northbridge'), [
    { text: 'Northbridge', name: true },
    { text: ' moved to gamma', name: false },
  ]);
  assert.deepEqual(parts('realm_renamed', { previous: 'Lake\u0001side', name: 'Lakeside Commons' }, 'Lakeside Commons')
    .filter((p) => p.name).map((p) => p.text), ['Lakeside', 'Lakeside Commons']);
});

test('a release starts with the GOS mark, unlisted realms with their icon, every other entry with its realm, and the network line with a globe', () => {
  const others = { version_released: 'gos', unlisted_created: 'unlisted', unlisted_removed: 'unlisted' };
  for (const kind of Object.keys(messages.en.activity.kind)) {
    assert.equal(entryIcon(entry(1, kind)), others[kind] ?? 'realm', kind);
  }
  const panel = readFileSync(new URL('./components/ActivityPanel.svelte', import.meta.url), 'utf8');
  const network = panel.match(/<p class="activity-network">[\s\S]*?<\/p>/)?.[0] ?? '';
  assert.match(network, /<svg class="activity-icon"[^>]*>\s*<circle/);
  assert.match(panel.match(/<p class="activity-network" data-activity-unlisted>[\s\S]*?<\/p>/)?.[0] ?? '', /<UnlistedIcon \/>/);
  assert.match(panel, /entryIcon\(entry\) === 'unlisted'\}\s*<UnlistedIcon \/>/);
  const gos = panel.match(/\{#if entryIcon\(entry\) === 'gos'\}([\s\S]*?)\{:else/)?.[1] ?? '';
  assert.match(gos, /<img class="activity-icon activity-mark" src=\{HOST_SPLASH_MARK_PATH\}/);
  assert.equal(HOST_SPLASH_MARK_PATH, '/images/logo.png');
  assert.ok(readFileSync(new URL(`../../static${HOST_SPLASH_MARK_PATH}`, import.meta.url)).length);
});

test("the release's mark is drawn in the network globe's gray, not the mark's own light one", () => {
  const panel = readFileSync(new URL('./components/ActivityPanel.svelte', import.meta.url), 'utf8');
  // brightness(0) makes the mark black; invert(p) then gives it the gray p × 255.
  const invert = Number(panel.match(/\.activity-mark\s*\{\s*filter:\s*brightness\(0\)\s+invert\((\d+)%\);\s*\}/)?.[1]);
  const tokens = readFileSync(new URL('./theme/tokens.css', import.meta.url), 'utf8');
  const tertiary = tokens.match(/--text-tertiary:\s*#([0-9a-f]{6});/i)?.[1] ?? '';
  assert.match(panel, /\.activity-icon\s*\{[^}]*color:\s*var\(--text-tertiary\)/);
  assert.equal(Math.round((invert / 100) * 255), parseInt(tertiary.slice(0, 2), 16));
  assert.equal(tertiary.toLowerCase(), tertiary.slice(0, 2).repeat(3).toLowerCase(), 'the tint is a gray');
});

test('in the panel a realm without a logo is a round letter like the logos; the cards keep their rounded squares', () => {
  const logo = readFileSync(new URL('./components/RealmLogo.svelte', import.meta.url), 'utf8');
  const rule = (selector) => logo.match(new RegExp(`${selector}\\s*\\{([^}]*)\\}`))?.[1] ?? '';
  assert.match(rule('\\.realm-logo,\\s*\\.realm-logo-fallback'), /border-radius:\s*8px;/);
  assert.match(rule('\\.small \\.realm-logo,\\s*\\.small \\.realm-logo-fallback'), /border-radius:\s*50%;/);
  const smallRadii = [...logo.matchAll(/([^{}]*\.small[^{}]*)\{([^}]*)\}/g)]
    .flatMap(([, , body]) => [...body.matchAll(/border-radius:\s*([^;]+);/g)].map((m) => m[1]));
  assert.deepEqual(smallRadii, ['50%'], 'no small rule rounds the logo or the letter differently');
});

test('a release notes link in the activity panel is shown only for an https address', () => {
  const panel = readFileSync(new URL('./components/ActivityPanel.svelte', import.meta.url), 'utf-8');
  assert.match(panel, /entry\.kind === 'version_released' && httpsHref\(entry\.values\?\.notes\)/);
  assert.match(panel, /href=\{httpsHref\(entry\.values\.notes\)\}/);
  assert.doesNotMatch(panel, /href=\{entry\.values\.notes\}/);
});
