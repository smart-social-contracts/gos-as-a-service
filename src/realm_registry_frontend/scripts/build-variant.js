/**
 * Which portal build this is: production (the default) or test (AGENTS.md, "Build variants").
 *
 * The bundle gets the answer as the compile-time constant `__GAAS_TEST_BUILD__` (vite.config.js). Every test path
 * of the portal (test identities, the test-flags panel, the `?testmode=1` / `?ii_bypass=1` overrides, the
 * registry's test flags) checks it first, so a production build drops that code instead of switching it off.
 * scripts/check_portal_variant.py (repo root) then checks the dist both ways.
 */

export const BUILD_VARIANTS = ['production', 'test'];

/**
 * The variant `GAAS_BUILD_VARIANT` asks for. Unset or empty is production; only the exact value `test` opts in,
 * and anything else fails the build rather than quietly building production.
 *
 * @param {Record<string, string | undefined>} env
 * @returns {'production' | 'test'}
 */
export function resolveBuildVariant(env) {
  const raw = env.GAAS_BUILD_VARIANT ?? '';
  if (raw === '') return 'production';
  if (raw === 'production' || raw === 'test') return raw;
  throw new Error(`GAAS_BUILD_VARIANT=${JSON.stringify(raw)}: expected one of ${BUILD_VARIANTS.join(', ')}`);
}
