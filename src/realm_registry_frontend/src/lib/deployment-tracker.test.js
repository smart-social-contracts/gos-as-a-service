/**
 * The page that follows a deployment polls the installer until the job is done (deployment-tracker.js). A job being
 * retried passes through "retrying" while the registry takes its credits again, and the page goes on polling through
 * it. Vite resolves `$lib`; the installer's answers are stubs.
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const here = dirname(fileURLToPath(import.meta.url));
const frontendRoot = join(here, '../..');

const mockModules = {
  '$app/environment': 'export const browser = true; export const building = false; export const dev = false;',
  '$lib/installer-queue.js': `
    export async function fetchDeploymentJobStatus() { return globalThis.trackerTest.answers.shift() ?? null; }
    export async function fetchDeployTaskStatus() { return null; }
    export function installerJobToDeploymentRow(job) { return { raw_status: job.status }; }`,
  '$lib/deployment-stage-timing.js': 'export function recordDeploymentStageObservation() {}',
};

const aliases = [
  ...Object.keys(mockModules).map((name) => ({
    find: new RegExp(`^${name.replace(/[$.*+?^()[\]{}|/\\]/g, '\\$&')}$`),
    replacement: `\0mock:${name}`,
  })),
  { find: '$lib', replacement: join(frontendRoot, 'src/lib') },
];

test('the page polls on through a retry until the deployment is done', async (t) => {
  const server = await createServer({
    configFile: false,
    root: frontendRoot,
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
    resolve: { alias: aliases },
    plugins: [
      {
        name: 'tracker-test-mocks',
        enforce: 'pre',
        resolveId: (id) => (id.startsWith('\0mock:') ? id : null),
        load: (id) => (id.startsWith('\0mock:') ? mockModules[id.slice('\0mock:'.length)] : null),
      },
    ],
  });
  t.after(async () => {
    await server.close();
    delete globalThis.trackerTest;
  });
  const statuses = ['failed', 'retrying', 'retrying', 'provisioning', 'extensions', 'completed', 'completed'];
  globalThis.trackerTest = { answers: statuses.map((status) => ({ status })) };
  const { startDeploymentJobPolling } = await server.ssrLoadModule('/src/lib/deployment-tracker.js');

  const seen = [];
  const stop = startDeploymentJobPolling('job-retry', (row) => seen.push(row.raw_status), 5);
  t.after(stop);
  const started = Date.now();
  while (!seen.includes('completed') && Date.now() - started < 3000) {
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.deepEqual(seen, ['failed', 'retrying', 'retrying', 'provisioning', 'extensions', 'completed']);
});
