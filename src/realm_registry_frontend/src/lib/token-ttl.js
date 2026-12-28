/**
 * How long a pairing token for an assistant lasts: the days asked for, else 30. A token always ends; the server
 * refuses more than 365 days.
 */
export const DEFAULT_TOKEN_TTL_DAYS = 30;
export const MAX_TOKEN_TTL_DAYS = 365;

/**
 * @param {unknown} input what the form holds
 * @returns {number}
 */
export function tokenTtlDays(input) {
	const n = parseInt(String(input ?? ''), 10);
	return Number.isFinite(n) && n > 0 ? Math.min(n, MAX_TOKEN_TTL_DAYS) : DEFAULT_TOKEN_TTL_DAYS;
}
