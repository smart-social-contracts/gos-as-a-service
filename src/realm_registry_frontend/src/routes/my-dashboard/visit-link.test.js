/**
 * Renders the real My Dashboard page in a DOM (happy-dom), with its canisters mocked, to check where a realm
 * card's link goes once the registry has answered.
 *
 * The page loads the installer's jobs first and the registry's rows after them, so the cards are drawn before
 * the rows arrive. A test of the helpers alone cannot see whether the cards are drawn again when they do: that is
 * Svelte's reactivity, so the page itself is compiled and mounted here (dashboard-harness.js).
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { PORTAL, PRINCIPAL, deferred, mountDashboard, waitFor } from './dashboard-harness.js';

const liveRealm = {
  job: {
    job_id: 'job-live',
    realm_name: 'Live Realm',
    status: 'completed',
    caller_principal: PRINCIPAL,
    backend_canister_id: 'aaaaa-live-backend',
    frontend_canister_id: 'bbbbb-live-frontend',
    created_at: 2,
  },
  record: { id: 'aaaaa-live-backend', name: 'Live Realm', url: `${PORTAL}/r/live-realm`, listing_status: 'live' },
};

const realmInSetup = {
  job: {
    job_id: 'job-setup',
    realm_name: 'Realm In Setup',
    status: 'completed',
    caller_principal: PRINCIPAL,
    backend_canister_id: 'mkkas-iiaaa-aaaas-qhidq-cai',
    frontend_canister_id: 'nhee4-haaaa-aaaas-qhiea-cai',
    created_at: 1,
  },
  record: {
    id: 'mkkas-iiaaa-aaaas-qhidq-cai',
    name: 'Realm In Setup',
    url: `${PORTAL}/r/staging-test-20-dec`,
    listing_status: 'setup',
  },
};

function visitLinks(document) {
  return [...document.querySelectorAll('a.visit-btn')].map((a) => ({
    href: a.getAttribute('href'),
    label: a.textContent.trim(),
  }));
}

test('a dashboard card links to the realm in the portal once the registry answers after the installer', async (t) => {
  const registryAnswers = deferred();
  const records = new Map([liveRealm, realmInSetup].map(({ record }) => [record.id, record]));
  const window = await mountDashboard(t, {
    jobs: [liveRealm.job, realmInSetup.job],
    async call(method, [id]) {
      if (method !== 'get_realm') throw new Error(`${method} is not mocked`);
      await registryAnswers.promise;
      return records.has(id) ? { Ok: records.get(id) } : { Err: 'not found' };
    },
  });

  // Drawn from the installer's jobs alone: the registry has not answered yet.
  await waitFor(() => visitLinks(window.document).length === 2);
  assert.deepEqual(visitLinks(window.document), [
    { href: 'https://bbbbb-live-frontend.icp0.io', label: 'Visit Realm →' },
    { href: 'https://nhee4-haaaa-aaaas-qhiea-cai.icp0.io', label: 'Visit Realm →' },
  ]);

  const inThePortal = [
    { href: `${PORTAL}/r/live-realm/`, label: 'Visit Realm →' },
    { href: `${PORTAL}/r/staging-test-20-dec/`, label: 'Continue setup →' },
  ];
  registryAnswers.resolve();
  await waitFor(() => JSON.stringify(visitLinks(window.document)) === JSON.stringify(inThePortal));
  assert.deepEqual(visitLinks(window.document), inThePortal);
});

