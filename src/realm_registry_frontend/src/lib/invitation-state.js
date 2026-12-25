/** Invitation mode and activation, as the portal pages read them from the registry. */

/**
 * Codes are issued in upper case and the registry hashes them exactly as sent, so a code
 * typed in lower case would be refused: normalise before sending.
 */
export function normalizeInvitationCode(code) {
	return String(code ?? '').trim().toUpperCase();
}

/** Signed in, invitation mode on, the registry said "not activated": the user must be invited first. */
export function awaitingInvitation({ invitationMode, signedIn, activated } = {}) {
	return invitationMode === true && signedIn === true && activated === false;
}

/**
 * Read the mode (anyone may) and, when it is on and someone is signed in, whether they are activated. The registry
 * tells that only to the principal itself, so it is asked through ``getSignedRegistry`` (the signed-in user's actor,
 * made only then); signed out, nothing is asked. Only the registry's "not_activated" means not activated. Any other
 * answer (a refusal, an error) or a mode that cannot be read gives ``unreadable: true`` and locks nobody out; the
 * registry still refuses a non-activated principal when it creates a deployment.
 *
 * @param {{ get_invitation_mode: Function }} registry
 * @param {() => Promise<{ is_principal_activated: Function }>} getSignedRegistry
 * @param {string | null} principalText the signed-in principal, or null when signed out
 * @param {boolean} iiBypass test mode: the invitation gate is off
 * @returns {Promise<{ invitationMode: boolean, activated: boolean, unreadable: boolean }>}
 */
export async function loadInvitationState(registry, getSignedRegistry, principalText, iiBypass) {
	let invitationMode;
	try {
		const mode = await registry.get_invitation_mode();
		invitationMode = mode?.Ok === 'enabled' && !iiBypass;
	} catch (e) {
		console.error('Invitation mode check failed:', e);
		return { invitationMode: false, activated: true, unreadable: true };
	}
	if (!invitationMode) return { invitationMode, activated: true, unreadable: false };
	if (!principalText) return { invitationMode, activated: false, unreadable: false };
	try {
		const reply = await (await getSignedRegistry()).is_principal_activated(principalText);
		if (reply?.Ok === 'activated' || reply?.Ok === 'open') return { invitationMode, activated: true, unreadable: false };
		if (reply?.Err === 'not_activated') return { invitationMode, activated: false, unreadable: false };
		console.error('Activation could not be read:', reply?.Err);
	} catch (e) {
		console.error('Activation check failed:', e);
	}
	return { invitationMode, activated: true, unreadable: true };
}
