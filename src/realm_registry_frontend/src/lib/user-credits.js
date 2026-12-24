/**
 * Spendable credits = balance on `realm_registry_backend` (what deploy uses).
 *
 * The registry tells an account's balance and transactions only to the account's own principal (and to the billing
 * service and controllers), so they are read with the signed-in user's actor, and never when nobody is signed in.
 * A read that is refused or fails gives null: the pages say the balance could not be read rather than show 0.
 */

/** Estimated ongoing hosting per live realm per calendar month (credits). */
export const MONTHLY_HOSTING_CREDITS_PER_REALM = 1;

function isCurrentMonth(timestampSec) {
  const d = new Date(Number(timestampSec) * 1000);
  const now = new Date();
  return d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth();
}

export function sumSpentThisMonth(transactions) {
  if (!Array.isArray(transactions)) return 0;
  return transactions
    .filter((t) => isCurrentMonth(t.timestamp))
    .filter((t) => t.transaction_type === 'spend' || t.transaction_type === 'hold')
    .reduce((sum, t) => sum + Math.abs(Number(t.amount) || 0), 0);
}

export function predictMonthlyCost(spentThisMonth, liveRealmCount) {
  const hosting = Math.max(0, Number(liveRealmCount) || 0) * MONTHLY_HOSTING_CREDITS_PER_REALM;
  return Number(spentThisMonth) + hosting;
}

/** The account's credits as the registry answers ``registry`` (a signed actor), or null if it did not. */
export async function readCreditsRecord(registry, principalText) {
  try {
    const result = await registry.get_credits(principalText);
    if (result && 'Ok' in result) {
      return {
        balance: Number(result.Ok.balance),
        total_purchased: Number(result.Ok.total_purchased),
        total_spent: Number(result.Ok.total_spent),
      };
    }
    console.warn('get_credits did not answer a balance:', result?.Err);
  } catch (e) {
    console.warn('get_credits failed', e);
  }
  return null;
}

/** The account's newest transactions as the registry answers ``registry``, or null if it did not. */
export async function readTransactions(registry, principalText) {
  try {
    const result = await registry.get_transactions(principalText, 100n);
    if (result && 'Ok' in result) {
      return result.Ok.map((t) => ({
        amount: Number(t.amount),
        transaction_type: t.transaction_type,
        timestamp: Number(t.timestamp),
      }));
    }
    console.warn('get_transactions did not answer:', result?.Err);
  } catch (e) {
    console.warn('get_transactions failed', e);
  }
  return null;
}

async function signedRegistry() {
  const { getAuthenticatedRegistryActor } = await import('$lib/canisters.js');
  return getAuthenticatedRegistryActor();
}

/** The signed-in user's balance, or null when nobody is signed in or it could not be read. */
export async function fetchUserCreditBalance(principalText) {
  if (!principalText) return null;
  try {
    const record = await readCreditsRecord(await signedRegistry(), principalText);
    return record ? record.balance : null;
  } catch (e) {
    console.warn('no signed registry actor', e);
    return null;
  }
}

/**
 * Balance, spending this month and the month's prediction for the signed-in user, or null when nobody is signed in
 * or the balance could not be read. Spending is null when the transactions could not be read.
 */
export async function fetchUserBillingSummary(principalText, liveRealmCount = 0) {
  if (!principalText) return null;
  let registry;
  try {
    registry = await signedRegistry();
  } catch (e) {
    console.warn('no signed registry actor', e);
    return null;
  }
  const record = await readCreditsRecord(registry, principalText);
  if (!record) return null;
  const transactions = await readTransactions(registry, principalText);
  const spentThisMonth = transactions ? sumSpentThisMonth(transactions) : null;
  return {
    ...record,
    spentThisMonth,
    predictedThisMonth: spentThisMonth === null ? null : predictMonthlyCost(spentThisMonth, liveRealmCount),
  };
}
