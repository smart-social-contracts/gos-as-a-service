/** Realm lifecycle stages — shared labels and colors across browse UI. */

export const REALM_STAGES = [
  {
    id: 'alpha',
    label: 'Alpha',
    color: '#06b6d4',
    /** The colour dark enough to read as words. */
    text: '#0e7490',
    /** Brighter pin fill for map markers (sidebar badges keep `color`). */
    marker: '#22d3ee',
    bg: 'rgba(6, 182, 212, 0.14)',
  },
  {
    id: 'beta',
    label: 'Beta',
    color: '#ca8a04',
    text: '#a16207',
    marker: '#facc15',
    bg: 'rgba(234, 179, 8, 0.18)',
  },
  {
    id: 'production',
    label: 'Live',
    color: '#16a34a',
    text: '#15803d',
    marker: '#22c55e',
    bg: 'rgba(34, 197, 94, 0.14)',
  },
  {
    id: 'deprecation',
    label: 'Winding Down',
    color: '#ea580c',
    text: '#c2410c',
    marker: '#fb923c',
    bg: 'rgba(249, 115, 22, 0.14)',
  },
  {
    id: 'terminated',
    label: 'Archived',
    color: '#dc2626',
    text: '#b91c1c',
    marker: '#f87171',
    bg: 'rgba(239, 68, 68, 0.14)',
  },
];

const DIMMED_MARKER = '#64748B';

/** The counts line's gray part: the realms that keep off the directory and the globe. Not a stage. */
export const UNLISTED_PART = { id: 'unlisted', label: 'Unlisted', marker: '#9CA3AF', labelKey: 'globe.unlisted' };

const ALWAYS_COUNTED = ['alpha', 'beta', 'production'];

/**
 * The parts of the counts line under the totals: Unlisted first, in gray, then the stages in their
 * order. Alpha, Beta and Live show even at zero; any other part with no realms is left out.
 * @param {{ stageCounts: Record<string, number>, unlisted?: number }} kpis
 */
export function kpiStageParts(kpis) {
  const stages = REALM_STAGES.filter(
    (stage) => kpis.stageCounts[stage.id] > 0 || ALWAYS_COUNTED.includes(stage.id),
  ).map((stage) => ({
    id: stage.id,
    label: stage.label,
    marker: stage.marker,
    labelKey: `stages.${stage.id}.label`,
    count: kpis.stageCounts[stage.id] || 0,
  }));
  return kpis.unlisted > 0 ? [{ ...UNLISTED_PART, count: kpis.unlisted }, ...stages] : stages;
}

/** @param {string | undefined | null} stageId */
export function stageMeta(stageId) {
  if (!stageId) return null;
  return REALM_STAGES.find((stage) => stage.id === stageId) ?? null;
}

/** @param {string | undefined | null} stageId */
export function stageLabel(stageId) {
  return stageMeta(stageId)?.label ?? 'Alpha';
}

/**
 * Map pin fill for a realm stage. Dimmed search mismatches use a neutral gray.
 * @param {string | undefined | null} stageId
 * @param {{ dimmed?: boolean }} [options]
 */
export function stageMarkerColor(stageId, { dimmed = false } = {}) {
  if (dimmed) return DIMMED_MARKER;
  return stageMeta(stageId)?.marker ?? stageMeta(stageId)?.color ?? '#22d3ee';
}
