import { LEGAL_CONTACT_EMAIL } from './legal-info.js';

/** Privacy Policy for the Alpha, in English only: the legal texts are not translated. Each section: heading and paragraphs (plain text). */
export const PRIVACY = {
  title: 'Privacy Policy',
  alphaNotice: 'Alpha version. This policy is a plain-language draft and has not yet been reviewed by a lawyer.',
  sections: [
    {
      heading: '1. Who is responsible',
      paragraphs: [
        `Smart Social Contracts is the controller for gos.earth and realmsgos.org. Contact for anything about your data: ${LEGAL_CONTACT_EMAIL}. This policy follows the Swiss Federal Act on Data Protection (revFADP) and the EU General Data Protection Regulation (GDPR).`,
      ],
    },
    {
      heading: '2. What we collect and why',
      paragraphs: [
        'Invitation request: your email address and your answers on the invitation form. The form is run by Tally (tally.so), which processes it for us. We use it to review your request and email you an invitation code.',
        'Account: your Internet Identity principal (a pseudonymous identifier, not your name), your credits, the hash of the invitation code you used, your unfinished realm setups and the realms you deploy. We use it to run the Service.',
        'AI assistant: the questions you ask, your principal and the realm you are in are sent to our assistant service (ggg-ai), which has an AI model of Infomaniak AI Services answer them. Conversations are stored in its database so you can come back to them; you can delete a conversation in the app.',
        'MCP server and AI assistants: if you connect an AI assistant (Claude, ChatGPT, …) to our MCP server, we store your approval of that connection (only hashes of its tokens) and an identity for it, which is what you grant power of attorney to. Anything the assistant does with that power is recorded in the realm as your action.',
        'Inside a realm, its organisers decide what it collects (for example an email address for notifications, or a passport proof) and are responsible for that data. This policy covers the platform.',
        'Your browser keeps preferences and drafts locally. We use no advertising or analytics trackers.',
      ],
    },
    {
      heading: '3. Data on the Internet Computer',
      paragraphs: [
        'The registry and every realm run on the Internet Computer, a public network of independent node machines in many countries. Data on it is replicated across nodes. Depending on the realm, it may be readable by anyone, including your principal, your membership, your votes and what you write.',
        'Such data can be very hard or impossible to delete or correct, even for us. This limits some of your rights below for on-chain data. Do not put personal data on-chain that you are not willing to have public for good.',
      ],
    },
    {
      heading: '4. Who else receives data',
      paragraphs: [
        'Tally (invitation form). Infomaniak (Switzerland): sends our email, including your invitation code, runs the AI model, and hosts the assistant and MCP servers and their databases (Public Cloud). Cloudflare (USA): network and proxy in front of the assistant and the MCP server. DiceBear (api.dicebear.com): receives your principal as the seed of your avatar image. OpenFreeMap (map tiles) and the Internet Computer dashboard API (node locations): they see only your IP address. The Internet Computer nodes that host the registry and the realms. We do not sell personal data.',
        'For Cloudflare and other recipients outside Switzerland and the EU/EEA we rely on adequacy decisions (such as the Data Privacy Framework) or standard contractual clauses. Internet Computer nodes are run by independent providers worldwide, and no adequacy decision or standard contractual clauses cover them. Data goes there because you choose to use a public network and because the Service needs it to work (art. 17 FADP, art. 49 GDPR).',
      ],
    },
    {
      heading: '5. Legal basis and retention',
      paragraphs: [
        'We process data to give you the access and features you asked for (contract), for our legitimate interest in running and securing the Alpha, and with your consent where you give it, for example on the invitation form. You can withdraw consent at any time.',
        'We keep invitation requests and assistant conversations only as long as the Alpha needs them, and we delete them when you ask. We may delete everything when the Alpha ends. We can delete a whole realm, but not single records in it, and copies may remain. On-chain data stays as described above.',
      ],
    },
    {
      heading: '6. Your rights',
      paragraphs: [
        `You may ask for access to your data, correction, deletion, restriction, a copy in a usable format, and object to our processing. Write to ${LEGAL_CONTACT_EMAIL} from the address you used on the form, and tell us your principal if the request concerns your account. We answer within 30 days. We may ask you to prove who you are.`,
        'You may also complain to the Swiss Federal Data Protection and Information Commissioner (FDPIC) or to the data protection authority in your EU country.',
      ],
    },
  ],
};
