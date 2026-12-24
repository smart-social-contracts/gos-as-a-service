/**
 * The installer's job statuses while a deployment is under way, from its turn in the queue to its registration.
 * `retrying` lasts from a click on Retry until the registry has taken the credits again, then becomes `provisioning`;
 * the installer refuses to retry or delete a job meanwhile.
 */
export const ACTIVE_JOB_STATUSES = new Set([
  'pending',
  'provisioning',
  'deploying',
  'verifying',
  'extensions',
  'registering',
  'retrying',
]);

/** @param {string} [status] an installer job status */
export function isActiveQueueStatus(status) {
  return ACTIVE_JOB_STATUSES.has((status || '').toLowerCase());
}
