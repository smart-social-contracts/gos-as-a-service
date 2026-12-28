/** The dashboard's realm list: the one status each row shows, and the filters over the list. */
import { isRealmInSetup } from './user-created-realms.js';
import { isFailedDeployment } from './wizard-draft-utils.js';

/** The filters in their order; the page leaves out one that has no realms. */
export const REALM_FILTERS = ['live', 'setup', 'progress', 'failed', 'destroyed'];

const status = (group, label) => ({ group, label: `dashboard.${label}` });

const DESTROY_STATUS = {
  destroying: status('progress', 'destroying_live_realm'),
  destroyed: status('destroyed', 'destroyed_realm'),
  destroy_failed: status('failed', 'status_destroy_failed'),
};

/**
 * The filter a card falls under, and the locale key of its status. A realm that waits for the registry's first answer
 * is under no filter but "All": it may be live or in setup.
 * @returns {{ group: string, label: string }}
 */
export function realmStatus(card, registryEntry, registryRead = true) {
  if (DESTROY_STATUS[card.cardKind]) return DESTROY_STATUS[card.cardKind];
  if (isFailedDeployment(card)) return status('failed', 'status_failed');
  if (card.progress?.isFailed) return status('failed', 'status_errors');
  if (card.progress?.isBlocked) return status('failed', 'status_blocked');
  if (card.progress?.isStalled) return status('failed', 'status_stalled');
  if (card.raw_status !== 'completed') return status('progress', 'status_deploying');
  if (registryEntry) return isRealmInSetup(registryEntry) ? status('setup', 'filter_setup') : status('live', 'filter_live');
  return registryRead ? status('progress', 'registering_realm') : status('unread', 'status_checking');
}

/** The rows of one filter ('all' for every one) whose realm's name or backend id contains the query. */
export function filterRealmRows(rows, query, group) {
  const text = query.trim().toLowerCase();
  return rows.filter(
    (row) =>
      (group === 'all' || row.status.group === group) &&
      [row.card.realm_name, row.card.backend_canister_id].some((value) => (value || '').toLowerCase().includes(text)),
  );
}
