/** The dashboard's realm list on the real page (dashboard-harness.js): what its rows say, and what their buttons do. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { PORTAL, PRINCIPAL, deferred, mountDashboard, waitFor } from './dashboard-harness.js';

const job = (n, realm_name, status, error = '') => ({
  job_id: `job-${n}`,
  realm_name,
  status,
  error,
  caller_principal: PRINCIPAL,
  backend_canister_id: status === 'completed' ? `backend-${n}` : '',
  frontend_canister_id: '',
  created_at: 1_790_000_000 - n,
});
const AGORA = job(1, 'Agora', 'completed');
const RIVER = job(4, 'River', 'failed', 'out of capacity');
const six = () => [
  AGORA,
  job(2, 'Harbour', 'completed'),
  job(3, 'New Town', 'completed'),
  RIVER,
  job(5, 'Hilltop', 'completed'),
  job(6, 'Unregistered', 'completed'),
];

/** The page over `jobs`; `answers` adds to what the registry and the installer answer, by method. */
async function mountList(t, jobs, { answers = {} } = {}) {
  const calls = [];
  const get_realm = (id) => {
    const found = jobs.find((j) => j.backend_canister_id === id && j.realm_name !== 'Unregistered');
    if (!found) return { Err: 'not found' };
    const listing_status = found.realm_name === 'New Town' ? 'setup' : 'live';
    return { Ok: { id, name: found.realm_name, url: `${PORTAL}/r/${found.job_id}`, listing_status } };
  };
  const { document } = await mountDashboard(t, {
    jobs,
    async call(method, args) {
      calls.push([method, args[0]]);
      const answer = { get_realm, ...answers }[method];
      if (!answer) throw new Error(`${method} is not mocked`);
      return answer(...args);
    },
  });
  const all = (selector) => [...document.querySelectorAll(selector)];
  const texts = (selector) => all(selector).map((e) => e.textContent.trim().replace(/\s+/g, ' '));
  const press = (selector, text = '') => all(selector).find((e) => e.textContent.includes(text)).click();
  const statuses = () => texts('.status-pill').map((label) => label.replace('dashboard.', ''));
  const until = async (check, what) => {
    await waitFor(check);
    assert.ok(check(), `${what}; the page says: ${texts('.realm-row').join(' | ')}`);
  };
  await until(() => jobs.length === 0 || (statuses().length > 0 && !statuses().includes('status_checking')), 'the registry answered');
  return { document, all, texts, press, statuses, until, calls, names: () => texts('.row-name') };
}

test('each realm shows one status, and a finished one no progress bar', async (t) => {
  const { document, texts, statuses } = await mountList(t, six());
  assert.deepEqual(statuses(), ['filter_live', 'filter_live', 'filter_setup', 'status_failed', 'filter_live', 'registering_realm']);
  assert.equal(document.querySelector('.progress-track'), null);
  assert.deepEqual(texts('.row-error'), ['out of capacity']);
  assert.deepEqual(texts('.visit-btn'), ['Visit Realm →', 'Visit Realm →', 'Continue setup →', 'Visit Realm →']);
});

test('the progress of a deployment does not depend on its place in the list', async (t) => {
  const registering = (n) => ({ ...job(n, `Town ${n}`, 'registering'), assets_verified: 1, expected_step_count: 5 });
  const { texts } = await mountList(t, [registering(1), registering(2)]);
  assert.deepEqual(texts('.progress-percent'), ['92%', '92%']);
});

test('a realm is being checked, not registering, until the registry has answered', async (t) => {
  const answer = deferred();
  const { document } = await mountDashboard(t, {
    jobs: [AGORA],
    call: async (method) => (method === 'get_realm' ? answer.promise : null),
  });
  const pill = () => document.querySelector('.status-pill')?.textContent;
  await waitFor(() => pill());
  assert.equal(pill(), 'dashboard.status_checking');
  answer.resolve({ Err: 'not found' });
  await waitFor(() => pill() === 'dashboard.registering_realm');
  assert.equal(pill(), 'dashboard.registering_realm');
});

test('the list narrows by filter and by search, and says how many it shows', async (t) => {
  const { document, all, texts, names, press, until } = await mountList(t, six());
  assert.deepEqual(texts('.filter-chip .count'), ['6', '3', '1', '1', '1']);
  press('.filter-chip', 'filter_setup');
  await until(() => names().length === 1, 'one realm in setup');
  assert.deepEqual(names(), ['New Town']);
  assert.deepEqual(texts('[role="status"]'), ['1 / 6']);
  press('.filter-chip', 'filter_all');
  const search = (value) => {
    const box = document.querySelector('.realm-search');
    box.value = value;
    box.dispatchEvent(new document.defaultView.Event('input'));
  };
  await until(() => all('.realm-row').length === 6, 'all again');
  search('agora');
  await until(() => names().length === 1, 'one found');
  assert.deepEqual(names(), ['Agora']);
  search('nothing like it');
  await until(() => texts('.empty-state p').includes('dashboard.no_realms_match'), 'none found');
});

test('a short list has no search or filters, and an empty one says so', async (t) => {
  await t.test('short', async (t) => {
    const { document } = await mountList(t, [AGORA]);
    assert.equal(document.querySelector('.realm-search, .filter-chip'), null);
  });
  await t.test('empty', async (t) => {
    const { texts, until } = await mountList(t, []);
    await until(() => texts('.empty-state p').includes('dashboard.no_realms_yet'), 'empty');
  });
});

test('removing a failed job clears a filter whose buttons go with it', async (t) => {
  const { names, all, press, until, calls } = await mountList(t, six(), { answers: { delete_deployment_job: () => ({}) } });
  press('.filter-chip', 'filter_failed');
  await until(() => names().length === 1, 'the failed one');
  press('.row-menu-items button', 'remove_failed_job');
  await until(() => all('.btn-confirm').length === 1, 'asks first');
  assert.ok(!calls.some(([method]) => method === 'delete_deployment_job'));
  press('.btn-confirm');
  await until(() => names().length === 5, 'the other five');
  assert.deepEqual(calls.filter(([method]) => method === 'delete_deployment_job'), [['delete_deployment_job', 'job-4']]);
  assert.equal(all('.filter-chip').length, 0);
});

test('a retry is sent, its error is shown, and a realm the registry cannot read then stays live', async (t) => {
  let broken = false;
  const jobs = [AGORA, RIVER];
  const { texts, press, statuses, until, calls } = await mountList(t, jobs, {
    answers: {
      get_realm: (id) => {
        if (broken) throw new Error('no answer');
        return id === 'backend-1' ? { Ok: { id, name: 'Agora', url: `${PORTAL}/r/agora`, listing_status: 'live' } } : { Err: 'not found' };
      },
      retry_deployment: () => {
        if (!broken) {
          broken = true;
          throw new Error('no credits');
        }
        jobs[1] = { ...RIVER, status: 'provisioning', error: '' };
      },
    },
  });
  press('.row-btn', 'Retry deploy');
  await until(() => texts('[role="alert"]').includes('no credits'), 'the error');
  press('.row-btn', 'Retry deploy');
  await until(() => statuses().includes('status_deploying'), 'deploying');
  assert.deepEqual(statuses(), ['filter_live', 'status_deploying']);
  assert.equal(calls.filter(([method, id]) => method === 'retry_deployment' && id === 'job-4').length, 2);
});

test('a deployment blocked on a permission offers no retry and says why', async (t) => {
  const { texts } = await mountList(t, [job(1, 'Agora', 'failed', 'managepermissions')]);
  assert.ok(!texts('.row-btn').includes('Retry deploy'));
  assert.ok(texts('.row-meta').some((text) => text.startsWith('Retry unavailable')));
});

test('a realm is destroyed only once confirmed; a failure keeps its ids and a retry, and the row can be removed', async (t) => {
  const jobs = [AGORA];
  let attempts = 0;
  const { all, texts, press, statuses, until } = await mountList(t, jobs, {
    answers: {
      realm_stages: () => ({ 'job-1': 'alpha' }),
      destroy_realm: () => {
        attempts += 1;
        if (attempts === 1) throw new Error('drain failed');
        jobs.length = 0;
      },
    },
  });
  press('.row-menu-items button', 'destroy_live_realm');
  await until(() => all('.btn-confirm').length === 1, 'asks first');
  assert.equal(attempts, 0);
  press('.btn-confirm');
  await until(() => statuses()[0] === 'status_destroy_failed', 'destroy failed');
  assert.deepEqual(texts('.row-error'), ['drain failed']);
  assert.deepEqual(texts('.row-ids'), ['Backend: backend-1 · Job: job-1']);
  press('.row-btn', 'destroy_failed_retry');
  await until(() => statuses()[0] === 'destroyed_realm', 'destroyed');
  assert.deepEqual(texts('.row-ids'), ['Backend: backend-1 · Job: job-1']);
  press('.row-link', 'remove_destroyed_realm');
  await until(() => all('.realm-row').length === 0, 'removed');
});

test('the principal is copied, and a refusal is said', async (t) => {
  const { document, texts, until } = await mountList(t, [AGORA]);
  const copied = [];
  const clipboard = { writeText: async (text) => copied.push(text) };
  Object.defineProperty(document.defaultView.navigator, 'clipboard', { value: clipboard, configurable: true });
  document.querySelector('.copy-btn').click();
  await until(() => texts('.copy-btn')[0] === 'dashboard.copied', 'copied');
  assert.deepEqual(copied, [PRINCIPAL]);
  clipboard.writeText = async () => {
    throw new Error('refused');
  };
  document.querySelector('.copy-btn').click();
  await until(() => texts('.copy-btn')[0] === 'dashboard.copy_failed', 'refused');
});

test('drafts show when there are some, and earlier deployments when asked for', async (t) => {
  const draft = { id: 'd1', realm_name: 'Seaside', current_step: 1, deploy_version: '0.8.2', updated_at: 1_790_000_000 };
  const earlier = { ...AGORA, job_id: 'job-0', status: 'failed', created_at: 1_780_000_000 };
  const { all, texts, press, until } = await mountList(t, [AGORA, earlier], {
    answers: {
      list_wizard_drafts: () => JSON.stringify({ success: true, drafts: [draft] }),
      delete_wizard_draft: () => JSON.stringify({ success: true }),
    },
  });
  await until(() => all('.realms-group').length === 2, 'the drafts');
  assert.match(texts('.realm-row')[0], /^Seaside .*v0\.8\.2/);
  press('.realm-row button', 'Delete');
  await until(() => all('.realms-group').length === 1, 'no drafts left');
  assert.equal(all('.deployment-history-link').length, 0);
  press('.deployment-history-toggle');
  await until(() => all('.deployment-history-link').length === 1, 'the earlier job');
  assert.match(texts('.deployment-history-item')[0], /^job-0 Failed/);
});
