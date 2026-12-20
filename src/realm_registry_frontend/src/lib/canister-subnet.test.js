import assert from 'node:assert/strict';
import test from 'node:test';
import { canisterSubnet, clearCanisterSubnetCache, looksLikeCanisterId } from './canister-subnet.js';

const REALM = 'mkkas-iiaaa-aaaas-qhidq-cai';
const SUBNET = '4utr6-xo2fz-v7fsb-t3wsg-k7sfl-cj2ba-ghdnd-kcrfo-xavdb-ebean-mqe';

test('only canister ids are looked up', () => {
  assert.equal(looksLikeCanisterId(REALM), true);
  assert.equal(looksLikeCanisterId(` ${REALM} `), true);
  // A listing a publisher owns has no canister, and a user principal is not one.
  for (const id of ['', null, undefined, 'tokyo-yui', 'pgf73-5mduj-x4pia-mj5ne-3hgdk-uf6r3-5qppw-s2hop-ux4la-ckfft-4qe']) {
    assert.equal(looksLikeCanisterId(id), false, String(id));
  }
});

test('a canister is read once, however many cards ask', async () => {
  clearCanisterSubnetCache();
  let reads = 0;
  const readSubnet = async (id) => {
    reads += 1;
    assert.equal(id, REALM);
    return SUBNET;
  };
  const answers = await Promise.all([1, 2, 3].map(() => canisterSubnet(REALM, { readSubnet })));
  assert.deepEqual(answers, [SUBNET, SUBNET, SUBNET]);
  assert.equal(await canisterSubnet(REALM, { readSubnet }), SUBNET);
  assert.equal(reads, 1);
});

test('a failed read answers empty and is tried again next time', async () => {
  clearCanisterSubnetCache();
  let reads = 0;
  const failing = async () => {
    reads += 1;
    throw new Error('offline');
  };
  assert.equal(await canisterSubnet(REALM, { readSubnet: failing }), '');
  await Promise.resolve();
  assert.equal(await canisterSubnet(REALM, { readSubnet: async () => SUBNET }), SUBNET);
  assert.equal(reads, 1);
});

test('no read for something that is not a canister id', async () => {
  clearCanisterSubnetCache();
  let reads = 0;
  // Counted, not assert.fail: canisterSubnet swallows a failing read, so a throw here would go unseen.
  const readSubnet = async () => {
    reads += 1;
    return SUBNET;
  };
  assert.equal(await canisterSubnet('', { readSubnet }), '');
  assert.equal(await canisterSubnet('tokyo-yui', { readSubnet }), '');
  assert.equal(await canisterSubnet('pgf73-5mduj-x4pia-mj5ne-3hgdk-uf6r3-5qppw-s2hop-ux4la-ckfft-4qe', { readSubnet }), '');
  assert.equal(reads, 0);
});
