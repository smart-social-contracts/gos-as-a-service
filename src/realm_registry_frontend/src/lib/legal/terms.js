import { LEGAL_CONTACT_EMAIL } from './legal-info.js';

/** Terms of Use for the Alpha, in English only: the legal texts are not translated. Each section: heading and paragraphs (plain text). */
export const TERMS = {
  title: 'Terms of Use',
  alphaNotice: 'Alpha version. These terms are a plain-language draft and have not yet been reviewed by a lawyer.',
  sections: [
    {
      heading: '1. Who we are',
      paragraphs: [
        `gos.earth and realmsgos.org (the "Service") are operated by Smart Social Contracts. Contact: ${LEGAL_CONTACT_EMAIL}.`,
      ],
    },
    {
      heading: '2. This is an Alpha',
      paragraphs: [
        'The Service is an early test version. During the Alpha, nothing is charged. Credits are free, given by invitation, and have no cash value.',
        'Features change or disappear without notice, may not work, and are provided without any guarantee of availability. Data, realms and credits may be reset or deleted at any time. Do not rely on the Service for anything important, and do not put anything in it that you cannot afford to lose.',
      ],
    },
    {
      heading: '3. Access and your account',
      paragraphs: [
        'Access is by invitation. You sign in with Internet Identity; your account is the principal it gives you. Keep your Internet Identity safe: we cannot recover it for you.',
        'You must be at least 16 years old. Do not share your invitation code.',
      ],
    },
    {
      heading: '4. Realms are run by their members',
      paragraphs: [
        'A realm is a self-governed community running on the Internet Computer. Its rules, treasury and decisions belong to its members, not to us. We provide the software and the platform; we are not a party to what members agree, vote or spend, and we do not decide disputes between them.',
        'You are responsible for what you create, post or propose in a realm, and for complying with the law that applies to you.',
      ],
    },
    {
      heading: '5. The blockchain is permanent',
      paragraphs: [
        'Realms store their data on the Internet Computer, a public network of independent nodes. Data written there is replicated across nodes, may be readable by anyone, and can be very hard or impossible to delete or change, even by us. Think before you publish personal data on-chain. See the Privacy Policy.',
      ],
    },
    {
      heading: '6. AI features and AI assistants',
      paragraphs: [
        'The in-app assistant and any AI you connect through our MCP server can be wrong. Check what they tell you before you act on it.',
        'If you give an AI assistant a power of attorney, it can vote, submit proposals or propose treasury transactions for you within the permissions and dates you set. What it does is recorded as your own action. You are responsible for it. You can revoke a power of attorney at any time on the realm\'s "Power of attorney" page.',
      ],
    },
    {
      heading: '7. Acceptable use',
      paragraphs: [
        'Do not use the Service to break the law, harm others, attack or overload the platform, or try to get around its limits. We may suspend access or remove a realm that does so.',
      ],
    },
    {
      heading: '8. No warranty, limited liability',
      paragraphs: [
        'The Service is provided "as is". To the extent the law allows, we are not liable for losses arising from its use, including lost data, lost credits or decisions taken in a realm. Nothing in these terms limits liability that cannot be limited by law, such as for intent or gross negligence.',
      ],
    },
    {
      heading: '9. Changes, law and courts',
      paragraphs: [
        'We may change these terms; the date above shows the current version. If you keep using the Service after a change, you accept it. We may end the Alpha or your access at any time.',
        'Swiss law applies, excluding its conflict-of-law rules. Mandatory consumer protection rules in your country of residence remain unaffected.',
      ],
    },
  ],
};
