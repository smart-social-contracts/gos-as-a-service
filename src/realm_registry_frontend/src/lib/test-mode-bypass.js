/** The test build's sign-in without Internet Identity (config.js). Pure: node:test loads it directly. */

/**
 * Whether the test build signs in without Internet Identity: as the registry's runtime flags say once they loaded,
 * else only when this build was made with VITE_TEST_MODE_II_BYPASS. A link (?ii_bypass=1) never turns it on: while
 * the flags have not loaded, nobody is signed in from a link.
 * @param {boolean} flagsReady
 * @param {boolean} backendFlag
 * @param {boolean} buildFlag
 */
export function iiBypassFrom(flagsReady, backendFlag, buildFlag) {
	if (flagsReady) return !!backendFlag;
	return !!buildFlag;
}
