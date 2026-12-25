/**
 * How long a pairing token for an assistant lasts: the days asked for, else 30. A token always ends; the server
 * also caps the days.
 */
export const DEFAULT_TOKEN_TTL_DAYS = 30;

/**
 * @param {unknown} input what the form holds
 * @returns {number}
 */
export function tokenTtlDays(input) {
	const n = parseInt(String(input ?? ''), 10);
	return Number.isFinite(n) && n > 0 ? n : DEFAULT_TOKEN_TTL_DAYS;
}
