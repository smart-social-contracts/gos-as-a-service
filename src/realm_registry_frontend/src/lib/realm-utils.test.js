import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import {
  acceptBrandingAssetUrl,
  acceptedRealmBackgroundUrl,
  acceptedRealmImageUrl,
  acceptSplashLogoUrl,
  brandingLogoUrls,
  BRANDING_LOGO_PATHS,
  clearSplashBrandHint,
  firstSplashLogoUrl,
  formatCount,
  formatLastActivity,
  resolvedRealmBackgroundUrl,
  resolvedRealmLogoUrl,
  isLocalHttpUrl,
  principalAvatar,
  HOST_SPLASH_MARK_PATH,
  isLeftoverBrandingBytes,
  isLeftoverPlatformLogoPath,
  isRealmBrandLogoPath,
  knownRealmBackgroundUrl,
  LEFTOVER_BRANDING_SHA256,
  pathnameFromAssetUrl,
  realmPhotoCredit,
  readSplashBrandHint,
  resolveAcceptedSplashLogoUrl,
  sha256Hex,
  splashLogoCandidates,
  splashLogoInputFromPortal,
  SPLASH_BRAND_HINT_STORAGE_KEY,
  writeSplashBrandHint,
} from './realm-utils.js';

function memoryStorage(initial = {}) {
  const data = { ...initial };
  return {
    getItem: (key) => (Object.prototype.hasOwnProperty.call(data, key) ? data[key] : null),
    setItem: (key, value) => {
      data[key] = String(value);
    },
    removeItem: (key) => {
      delete data[key];
    },
  };
}

const testdata = join(dirname(fileURLToPath(import.meta.url)), 'testdata');

test('a listing background wins over the frontend one', () => {
  const photo = 'https://epywb-ryaaa-aaaas-qg7za-cai.icp0.io/listings/x/background.jpg?v=1';
  assert.equal(resolvedRealmBackgroundUrl({ background: photo, frontend_canister_id: 'aaaaa-aa' }), photo);
  assert.equal(
    resolvedRealmBackgroundUrl({ frontend_canister_id: 'aaaaa-aa' }),
    'https://aaaaa-aa.icp0.io/custom/background.png'
  );
  assert.equal(resolvedRealmBackgroundUrl({ background: 'http://x/y.jpg' }), '');
});

test('a local portal shows a listing image a local file registry serves, and no other http one', () => {
  const photo = 'http://74rwa-a3777-77775-aaaia-cai.localhost:8001/listings/x/background.jpg?v=1';
  const logo = 'http://localhost:8001/listings/x/logo.svg';
  assert.equal(resolvedRealmBackgroundUrl({ background: photo }, true), photo);
  assert.equal(resolvedRealmLogoUrl({ logo }, true), logo);
  assert.equal(resolvedRealmBackgroundUrl({ background: photo }, false), '');
  assert.equal(resolvedRealmLogoUrl({ logo }, false), null);
  for (const other of ['http://x/y.jpg', 'http://localhost.example.org/y.jpg', 'http://u:p@x.localhost:8001/y.jpg']) {
    assert.equal(resolvedRealmBackgroundUrl({ background: other }, true), '', other);
  }
  assert.equal(isLocalHttpUrl('https://x.localhost/y.jpg'), false);
});

test('brandingLogoUrls is empty without a frontend canister', () => {
  assert.deepEqual(brandingLogoUrls(''), []);
  assert.deepEqual(brandingLogoUrls(null), []);
  assert.deepEqual(brandingLogoUrls(undefined), []);
});

test('brandingLogoUrls probes custom logo then root logo', () => {
  const id = 'abcde-aaaaa-aaaan-aaaaq-cai';
  assert.deepEqual(brandingLogoUrls(id), [
    `https://${id}.icp0.io/custom/logo.png`,
    `https://${id}.icp0.io/logo.png`,
  ]);
  assert.deepEqual(BRANDING_LOGO_PATHS, ['/custom/logo.png', '/logo.png']);
});

test('leftover platform paths include clover and GOS planet, not /custom/logo.png', () => {
  assert.equal(isLeftoverPlatformLogoPath('/images/logo.png'), true);
  assert.equal(isLeftoverPlatformLogoPath('/images/logo_sphere_only.svg'), true);
  assert.equal(
    isLeftoverPlatformLogoPath('https://abcde-aaaaa-aaaan-aaaaq-cai.icp0.io/images/logo.png'),
    true
  );
  assert.equal(isLeftoverPlatformLogoPath('/custom/logo.png'), false);
  assert.equal(isRealmBrandLogoPath('/custom/logo.png'), true);
  assert.equal(isRealmBrandLogoPath('https://example.icp0.io/custom/logo.png'), true);
  assert.equal(pathnameFromAssetUrl('https://example.icp0.io/custom/logo.png'), '/custom/logo.png');
});

test('host splash mark is the GaaS logo under /images/, never leftover /custom/logo.png', () => {
  assert.equal(HOST_SPLASH_MARK_PATH, '/images/logo.png');
  assert.equal(isLeftoverPlatformLogoPath(HOST_SPLASH_MARK_PATH), true);
  assert.equal(isRealmBrandLogoPath(HOST_SPLASH_MARK_PATH), false);
});

test('leftover hashes include clover, shipped Syntropia DNA, and shipped city background', () => {
  assert.ok(LEFTOVER_BRANDING_SHA256.has('85bf3e1f45bce760e07987764c7435c2c0744db49092d5721cb7a33c25c40898'));
  assert.ok(LEFTOVER_BRANDING_SHA256.has('ad61a953728bad3317cec825379f8b00022cda8f48572be34df74f4f65cc70a2'));
  assert.ok(LEFTOVER_BRANDING_SHA256.has('a2852f05b5ae66b26f169d8efc128326fcdb64dee2915d251e66df477881fed4'));
});

test('splashLogoCandidates prefers configured logo_url and skips leftover paths', () => {
  const id = 'abcde-aaaaa-aaaan-aaaaq-cai';
  assert.deepEqual(
    splashLogoCandidates({
      frontendCanisterId: id,
      configuredLogoUrl: '/images/logo_sphere_only.svg',
    }),
    [`https://${id}.icp0.io/custom/logo.png`, `https://${id}.icp0.io/logo.png`]
  );
  assert.deepEqual(
    splashLogoCandidates({
      frontendCanisterId: id,
      configuredLogoUrl: 'https://files.example/real-brand.png',
    }),
    [
      'https://files.example/real-brand.png',
      `https://${id}.icp0.io/custom/logo.png`,
      `https://${id}.icp0.io/logo.png`,
    ]
  );
  assert.deepEqual(splashLogoCandidates({ frontendCanisterId: '', configuredLogoUrl: '' }), []);
});

test('firstSplashLogoUrl is /custom/logo.png as soon as the frontend canister is known', () => {
  const id = 'wumyk-tiaaa-aaaae-agz6q-cai';
  assert.equal(firstSplashLogoUrl({ frontendCanisterId: id }), `https://${id}.icp0.io/custom/logo.png`);
  assert.equal(
    firstSplashLogoUrl({ frontendCanisterId: id, configuredLogoUrl: '/custom/logo.png' }),
    `https://${id}.icp0.io/custom/logo.png`
  );
  assert.equal(firstSplashLogoUrl({ frontendCanisterId: '', configuredLogoUrl: '/custom/logo.png' }), '');
});

test('splash brand hint persists slug → frontend canister for the first splash frame', () => {
  const storage = memoryStorage();
  const id = 'wumyk-tiaaa-aaaae-agz6q-cai';
  assert.equal(readSplashBrandHint('RealmTest6', storage), null);
  writeSplashBrandHint(
    'RealmTest6',
    { frontendCanisterId: id, configuredLogoUrl: '/custom/logo.png' },
    storage
  );
  const hint = readSplashBrandHint('realmtest6', storage);
  assert.deepEqual(hint, {
    frontendCanisterId: id,
    configuredLogoUrl: '/custom/logo.png',
  });
  assert.equal(firstSplashLogoUrl(hint), `https://${id}.icp0.io/custom/logo.png`);
  assert.equal(
    firstSplashLogoUrl(splashLogoInputFromPortal({ splashHint: hint })),
    `https://${id}.icp0.io/custom/logo.png`
  );
  assert.match(storage.getItem(SPLASH_BRAND_HINT_STORAGE_KEY), /wumyk-tiaaa-aaaae-agz6q-cai/);
  clearSplashBrandHint('realmtest6', storage);
  assert.equal(readSplashBrandHint('realmtest6', storage), null);
});

test('splashLogoInputFromPortal prefers resolved realm over splash hint', () => {
  const id = 'abcde-aaaaa-aaaan-aaaaq-cai';
  assert.deepEqual(
    splashLogoInputFromPortal({
      splashHint: { frontendCanisterId: 'old-id', configuredLogoUrl: '/custom/logo.png' },
      realm: { frontendCanisterId: id, logoUrl: 'https://files.example/brand.png' },
    }),
    { frontendCanisterId: id, configuredLogoUrl: 'https://files.example/brand.png' }
  );
  assert.equal(
    firstSplashLogoUrl(
      splashLogoInputFromPortal({
        splashHint: { frontendCanisterId: id, configuredLogoUrl: '' },
      })
    ),
    `https://${id}.icp0.io/custom/logo.png`
  );
});

test('resolveAcceptedSplashLogoUrl walks candidates and skips leftovers / 404s', async () => {
  const id = 'abcde-aaaaa-aaaan-aaaaq-cai';
  const real = new Uint8Array([1, 2, 3, 4, 5]);
  const fetchImpl = async (url) => {
    const u = String(url);
    if (u.includes('/custom/logo.png')) return { ok: false };
    if (u.includes('/logo.png')) {
      return {
        ok: true,
        headers: { get: () => 'image/png' },
        arrayBuffer: async () => real.buffer,
      };
    }
    return { ok: false };
  };

  assert.equal(
    await resolveAcceptedSplashLogoUrl({ frontendCanisterId: id, configuredLogoUrl: '' }, fetchImpl),
    `https://${id}.icp0.io/logo.png`
  );
  assert.equal(
    await resolveAcceptedSplashLogoUrl(
      { frontendCanisterId: id, configuredLogoUrl: '/images/logo_sphere_only.svg' },
      fetchImpl
    ),
    `https://${id}.icp0.io/logo.png`
  );
  assert.equal(await resolveAcceptedSplashLogoUrl({ frontendCanisterId: id }, async () => ({ ok: false })), '');
});

test('resolveAcceptedSplashLogoUrl never falls back to the retired clover at /images/logo.png', async () => {
  const id = 'abcde-aaaaa-aaaan-aaaaq-cai';
  const clover = readFileSync(join(testdata, 'leftover-clover-logo.png'));
  const fetchImpl = async (url) => {
    const u = String(url);
    if (u.includes('/custom/logo.png')) return { ok: false };
    if (u.endsWith('.icp0.io/logo.png')) return { ok: false };
    if (u.includes('/images/logo.png')) {
      return {
        ok: true,
        headers: { get: () => 'image/png' },
        arrayBuffer: async () => bufferOf(clover),
      };
    }
    return { ok: false };
  };

  assert.equal(await resolveAcceptedSplashLogoUrl({ frontendCanisterId: id }, fetchImpl), '');
  assert.equal(
    await acceptSplashLogoUrl(`https://${id}.icp0.io/images/logo.png`, fetchImpl),
    false
  );
});

function bufferOf(fileBytes) {
  return fileBytes.buffer.slice(fileBytes.byteOffset, fileBytes.byteOffset + fileBytes.byteLength);
}

function okPngFetch(fileBytes) {
  const buf = bufferOf(fileBytes);
  return async () => ({
    ok: true,
    headers: { get: () => 'image/png' },
    arrayBuffer: async () => buf,
  });
}

test('a realm background is downloaded and checked once, and only a real image is kept', async () => {
  const photo = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 4]);
  let fetches = 0;
  const fetchPhoto = async (...args) => {
    fetches += 1;
    return okPngFetch(photo)(...args);
  };
  const realm = {
    background: 'https://epywb-ryaaa-aaaas-qg7za-cai.icp0.io/listings/once/background.jpg?v=1',
    background_credit: 'Photo: A. Author, CC BY 4.0, Wikimedia Commons',
  };

  assert.equal(knownRealmBackgroundUrl(realm), undefined);
  const [first, second] = await Promise.all([
    acceptedRealmBackgroundUrl(realm, fetchPhoto),
    acceptedRealmBackgroundUrl(realm, fetchPhoto),
  ]);
  assert.equal(first, realm.background);
  assert.equal(second, realm.background);
  assert.equal(await acceptedRealmBackgroundUrl(realm, fetchPhoto), realm.background);
  assert.equal(fetches, 1);
  assert.equal(knownRealmBackgroundUrl(realm), realm.background);

  const html = { frontend_canister_id: 'bbbbb-bb' };
  const notAnImage = async () => ({
    ok: true,
    headers: { get: () => 'text/html' },
    arrayBuffer: async () => new TextEncoder().encode('<!doctype html>').buffer,
  });
  assert.equal(await acceptedRealmBackgroundUrl(html, notAnImage), '');
  assert.equal(knownRealmBackgroundUrl(html), '');
  assert.equal(knownRealmBackgroundUrl({}), '');
});

test('a realm background whose fetch fails is checked again next time', async () => {
  const realm = { background: 'https://epywb-ryaaa-aaaas-qg7za-cai.icp0.io/listings/retry/background.jpg?v=1' };
  const offline = async () => {
    throw new TypeError('network down');
  };
  assert.equal(await acceptedRealmBackgroundUrl(realm, offline), '');
  assert.equal(knownRealmBackgroundUrl(realm), undefined);
  const photo = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 5, 6]);
  assert.equal(await acceptedRealmBackgroundUrl(realm, okPngFetch(photo)), realm.background);
});

test('a realm logo is downloaded and checked once, however many entries show it', async () => {
  const logo = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 7, 7]);
  const fetched = [];
  const fetchLogo = async (url, ...rest) => {
    fetched.push(url);
    return okPngFetch(logo)(url, ...rest);
  };
  const north = { id: 'n', name: 'Northbridge', logo: 'https://north.example/once/logo.png' };
  const lake = { id: 'l', name: 'Lakeside', frontend_canister_id: 'eeeee-ee' };
  const shown = [north, north, lake, north, { id: 'gone', name: 'Eastwick' }];

  const urls = await Promise.all(shown.map((realm) => acceptedRealmImageUrl(resolvedRealmLogoUrl(realm), fetchLogo)));

  assert.deepEqual(urls, [north.logo, north.logo, 'https://eeeee-ee.icp0.io/custom/logo.png', north.logo, '']);
  assert.deepEqual(fetched, [north.logo, 'https://eeeee-ee.icp0.io/custom/logo.png']);
});

test('only the listing\'s own photo carries its credit', () => {
  const realm = { background: 'https://fr.icp0.io/listings/x/background.jpg', background_credit: 'Photo: B, CC0' };
  assert.equal(realmPhotoCredit(realm, realm.background), 'Photo: B, CC0');
  assert.equal(realmPhotoCredit(realm, 'https://aaaaa-aa.icp0.io/custom/background.png'), '');
  assert.equal(realmPhotoCredit(realm, ''), '');
});

test('shipped Syntropia DNA and city bytes are leftover; clover leftover is still rejected', async () => {
  const syntropia = readFileSync(join(testdata, 'syntropia-realm-logo.png'));
  const city = readFileSync(join(testdata, 'leftover-city-background.png'));
  const clover = readFileSync(join(testdata, 'leftover-clover-logo.png'));

  assert.equal(await sha256Hex(syntropia), 'ad61a953728bad3317cec825379f8b00022cda8f48572be34df74f4f65cc70a2');
  assert.equal(await sha256Hex(city), 'a2852f05b5ae66b26f169d8efc128326fcdb64dee2915d251e66df477881fed4');
  assert.equal(await isLeftoverBrandingBytes(syntropia), true);
  assert.equal(await isLeftoverBrandingBytes(city), true);
  assert.equal(await isLeftoverBrandingBytes(clover), true);
  assert.equal(
    await acceptSplashLogoUrl('https://realm.example/custom/logo.png', okPngFetch(syntropia)),
    false
  );
  assert.equal(
    await acceptBrandingAssetUrl('https://realm.example/custom/background.png', okPngFetch(city)),
    false
  );
  assert.equal(
    await acceptSplashLogoUrl('https://realm.example/images/logo.png', okPngFetch(clover)),
    false
  );
});

test('a founder-uploaded mark at /custom/logo.png is still accepted', async () => {
  const uploaded = readFileSync(join(testdata, 'leftover-clover-logo.png'));
  const uploadedCopy = Buffer.from(uploaded);
  uploadedCopy[uploadedCopy.length - 1] ^= 0xff;

  assert.equal(await isLeftoverBrandingBytes(uploadedCopy), false);
  assert.equal(
    await acceptSplashLogoUrl('https://realm.example/custom/logo.png', okPngFetch(uploadedCopy)),
    true
  );
  assert.equal(
    await acceptBrandingAssetUrl('https://realm.example/custom/background.png', okPngFetch(uploadedCopy)),
    true
  );
});

test('acceptSplashLogoUrl rejects leftover paths / failed fetches and accepts a real mark', async () => {
  const real = new Uint8Array([1, 2, 3, 4, 5]);
  assert.equal(await isLeftoverBrandingBytes(real), false);
  assert.ok((await sha256Hex(real)).length === 64);

  const accepted = await acceptSplashLogoUrl('https://realm.example/custom/logo.png', async () => ({
    ok: true,
    headers: { get: () => 'image/png' },
    arrayBuffer: async () => real.buffer,
  }));
  assert.equal(accepted, true);

  assert.equal(
    await acceptSplashLogoUrl('/images/logo.png', async () => ({
      ok: true,
      arrayBuffer: async () => real.buffer,
    })),
    false
  );
  assert.equal(
    await acceptSplashLogoUrl('https://realm.example/custom/logo.png', async () => ({ ok: false })),
    false
  );

  const html = new TextEncoder().encode('<!doctype html><html><body>SPA</body></html>');
  assert.equal(
    await acceptSplashLogoUrl('https://realm.example/logo.png', async () => ({
      ok: true,
      headers: { get: () => 'text/html' },
      arrayBuffer: async () => html.buffer,
    })),
    false
  );
});

const fakeT = (key, opts) => `${key}${opts?.values ? JSON.stringify(opts.values) : ''}`;

test('formatLastActivity is empty when the realm never reported activity', () => {
  assert.equal(formatLastActivity(0, fakeT, 'en'), '');
  assert.equal(formatLastActivity(undefined, fakeT, 'en'), '');
});

test('formatLastActivity says how long ago the realm was active', () => {
  const now = 1_800_000_000_000;
  assert.equal(
    formatLastActivity(now / 1000 - 7200, fakeT, 'en', now),
    'card.active{"when":"time.hours_ago{\\"count\\":2}"}'
  );
});

test('formatLastActivity calls a realm quiet after 90 days', () => {
  const now = 1_800_000_000_000;
  assert.equal(formatLastActivity(now / 1000 - 91 * 86400, fakeT, 'en', now), 'card.no_recent_activity');
  assert.notEqual(formatLastActivity(now / 1000 - 89 * 86400, fakeT, 'en', now), 'card.no_recent_activity');
});

test('formatCount groups digits for the locale', () => {
  assert.equal(formatCount(127499, 'en'), '127,499');
  assert.equal(formatCount(127499, 'de'), '127.499');
  assert.equal(formatCount(undefined, 'en'), '0');
});

test('an account picture is drawn in the page, the same each time and another for each principal', () => {
  const [one, two] = ['aaaaa-aa', '2vxsx-fae'].map(principalAvatar);
  assert.match(decodeURIComponent(one), /^data:image\/svg\+xml,<svg [^>]+>.*<\/svg>$/);
  assert.equal(one, principalAvatar('aaaaa-aa'));
  assert.notEqual(one, two);
  assert.equal(one.includes('aaaaa'), false);
  for (const file of ['components/AccountMenu.svelte', '../../static/.ic-assets.json5']) {
    assert.equal(readFileSync(join(testdata, '..', file), 'utf-8').includes('dicebear'), false, file);
  }
});
