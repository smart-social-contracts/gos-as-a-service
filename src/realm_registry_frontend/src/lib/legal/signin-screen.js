/**
 * What people read and accept before they sign in: the registry's `signin` text (legal-text.js). A browser asks once,
 * and again when the text has changed. auth.js's `login` goes through here; SignInScreen.svelte draws it.
 */
import { get, writable } from 'svelte/store';
import { loadLegalText } from './legal-text.js';

export const ACCEPTED_KEY = 'signin_screen_accepted';

/** The text, null until it is read. @type {import('svelte/store').Writable<import('./legal-text.js').LegalText | null>} */
export const signInText = writable(null);

/** The screen's two ways out while it is open, else null. @type {import('svelte/store').Writable<{ accept: () => void, cancel: () => void } | null>} */
export const signInScreen = writable(null);

let ask = null;

/** Reads the text, so that it is there when somebody signs in. @param {(args: string) => Promise<string>} [question] the registry's `get_legal_text` */
export async function readSignInText(question = ask) {
  ask = question;
  signInText.set(null);
  signInText.set(await loadLegalText(ask, 'signin'));
}

/** The version with its date: a registry that is set up again counts from 1 again. */
const nameOf = ({ version, versions }) => `${version}:${versions.at(-1)}`;

function accepted(text) {
  try {
    return localStorage.getItem(ACCEPTED_KEY) === nameOf(text);
  } catch {
    return false; // no storage: it asks each time
  }
}

/**
 * `signIn()` at once when there is nothing to accept, else from the screen's own button. It is never called later than
 * the click: Internet Identity opens in that tick only.
 * @template T
 * @param {() => Promise<T>} signIn
 * @param {T} cancelled what somebody who gives up gets
 * @returns {Promise<T>}
 */
export function throughSignInScreen(signIn, cancelled) {
  const text = get(signInText);
  if (text && !text.failed && (!text.version || accepted(text))) return signIn();
  if (text?.failed) void readSignInText();
  return new Promise((resolve) => {
    signInScreen.set({
      accept() {
        try {
          localStorage.setItem(ACCEPTED_KEY, nameOf(get(signInText)));
        } catch {
          // no storage: it asks again next time
        }
        signInScreen.set(null);
        resolve(signIn());
      },
      cancel() {
        signInScreen.set(null);
        resolve(cancelled);
      },
    });
  });
}
