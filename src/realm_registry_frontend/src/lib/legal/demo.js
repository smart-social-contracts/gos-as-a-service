import { LEGAL_CONTACT_EMAIL } from './legal-info.js';

/**
 * What the demo portal (and staging, which shares its data) adds to the Privacy Policy and the Terms of Use, in
 * English only like the rest of the legal texts. The
 * demo is browse-only: registration codes are not published, so a visitor can write nothing others see. The texts
 * are the CLFO's (.ceo/clfo/launch/demo-environment.md, 27 Nov 2026); publishing codes needs them rewritten first.
 */

/** When the demo's additions last changed: a demo page shows these dates, production keeps its own. */
const DEMO_PRIVACY_LAST_UPDATED = '2026-12-08';
const DEMO_TERMS_LAST_UPDATED = '2026-12-08';

const DEMO_PRIVACY_SECTION = {
  heading: '7. Demo environment',
  paragraphs: [
    'demo.gos.earth, demo.realmsgos.org and the realms reached from them are a public demo. Anyone can sign in with Internet Identity and look around, without an invitation. The cities, people, proposals and amounts in it are simulated.',
    'When you sign in, we process your Internet Identity principal. In the demo you can browse the realms and ask the AI assistant. You cannot post anything that other visitors see. Your conversations with the assistant are private to you and are kept as described in section 2. We use this data only to run the demo. Legal basis: providing the service you asked for (GDPR Art. 6(1)(b)). Please do not enter real personal data, yours or anyone else\'s.',
    'We reset the demo at least once every three months and when it closes. Copies on the Internet Computer may remain, as described in section 3.',
    'Services your browser contacts directly in the demo. They see your IP address, and some see more: Internet Identity and the Internet Computer\'s gateways (icp0.io, icp-api.io); Google Fonts (Google, USA); unpkg.com, for the code of the editor, maps and PDFs; map tiles from OpenStreetMap (United Kingdom) and OpenFreeMap (Hungary); the Internet Computer dashboard API, for node locations; GitHub (USA), for documents and the codex; DiceBear (Germany), for avatar images. It receives your principal as the seed.',
    'The assistant sends your questions, your principal and the realm you are in to our assistant service through Cloudflare (USA), and an AI model of Infomaniak AI Services (Switzerland) writes the answers.',
    // No subnet and no country is named: the demo can be redeployed onto other subnets at any time.
    'The demo runs on Internet Computer subnets. Their nodes are run by independent node providers in many countries, and these usually include countries with no adequate data protection under Swiss law or the GDPR. The subnets, and with them the countries, can change whenever we redeploy the demo; the Internet Computer dashboard (dashboard.internetcomputer.org) shows where the nodes of each subnet are. No contractual safeguards cover the node providers. Your data goes there only because it is directly needed to provide the demo you asked for (FADP Art. 17(1)(b); GDPR Art. 49(1)(b)). This is one more reason not to enter real personal data.',
    'The technical logs of the demo\'s canisters can be read by anyone. They may contain principals and the text of error messages, including your principal when an operation on your record fails.',
  ],
};

const DEMO_TERMS_ADDENDUM = {
  heading: 'Public demo',
  paragraphs: [
    `This is a public demo with simulated data. Anyone may sign in with Internet Identity; no invitation is needed. Nothing in it is an offer, a payment, or a decision of any real city or institution. EUR amounts and tokens have no value and cannot be paid out. We reset the demo at least once every three months and when it closes. We may change, reset, redeploy or close the demo at any time, without notice. Do not post illegal content or real personal data. We may remove any content and block any principal. Report content to ${LEGAL_CONTACT_EMAIL}. You must be at least 16. Otherwise the terms below apply.`,
  ],
};

// The sentence of the terms the demo addendum replaces: on the demo, access is not by invitation.
const BY_INVITATION = 'Access is by invitation. ';

/** The Privacy Policy with the demo's section after the others. */
export function demoPrivacy(privacy) {
  return {
    ...privacy,
    lastUpdated: DEMO_PRIVACY_LAST_UPDATED,
    sections: [...privacy.sections, DEMO_PRIVACY_SECTION],
  };
}

/** The Terms of Use with the demo addendum first, and without the sentence it replaces. */
export function demoTerms(terms) {
  return {
    ...terms,
    lastUpdated: DEMO_TERMS_LAST_UPDATED,
    sections: [
      DEMO_TERMS_ADDENDUM,
      ...terms.sections.map((section) => ({
        ...section,
        paragraphs: section.paragraphs.map((paragraph) => paragraph.replace(BY_INVITATION, '')),
      })),
    ],
  };
}
