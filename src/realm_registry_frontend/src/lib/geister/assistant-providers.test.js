import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  PERSONAL_PROVIDER_IDS,
  PERSONAL_PROVIDERS,
  getPersonalProvider,
  isPersonalProviderId,
  normalizeConnectedProviders,
  providerLabelMentionsCloud,
  shouldOfferPersonalConnect,
} from './assistant-providers.js';

const en = JSON.parse(
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '../i18n/locales/en.json'), 'utf8'),
);

const PRODUCTS = /ChatGPT|Claude|Grok|Gemini|Copilot/;

test('the personal provider is one AI agent, named by no product', () => {
  assert.deepEqual([...PERSONAL_PROVIDER_IDS], ['agent']);
  assert.deepEqual(
    PERSONAL_PROVIDERS.map((p) => p.label),
    ['AI agent'],
  );
  for (const step of PERSONAL_PROVIDERS[0].stepDefaults) assert.doesNotMatch(step, PRODUCTS);
});

test('copy never calls Claude Cloud', () => {
  for (const provider of PERSONAL_PROVIDERS) {
    assert.equal(providerLabelMentionsCloud(provider.label), false);
    assert.doesNotMatch(provider.label, /cloud/i);
    for (const step of provider.stepDefaults) {
      assert.doesNotMatch(step, /\bcloud\b/i);
      assert.doesNotMatch(step, /cursor cloud/i);
    }
  }
  assert.equal(getPersonalProvider('agent')?.label, 'AI agent');
});

test('unknown ids are rejected', () => {
  assert.equal(isPersonalProviderId('agent'), true);
  assert.equal(isPersonalProviderId('claude'), false);
  assert.equal(isPersonalProviderId('cloud'), false);
  assert.equal(getPersonalProvider('cloud'), null);
  assert.deepEqual(normalizeConnectedProviders(['agent', 'cloud', 'agent']), ['agent']);
});

test('a provider saved before the one generic agent counts as the agent', () => {
  assert.deepEqual(normalizeConnectedProviders(['claude', 'grok']), ['agent']);
  assert.deepEqual(normalizeConnectedProviders(['chatgpt', 'cloud']), ['agent']);
  assert.equal(shouldOfferPersonalConnect({ connectedProviders: ['claude'] }), false);
});

test('first-open offers connect until a provider is connected or dismissed', () => {
  assert.equal(shouldOfferPersonalConnect({}), true);
  assert.equal(shouldOfferPersonalConnect({ connectedProviders: [], dismissConnectSuggestion: false }), true);
  assert.equal(shouldOfferPersonalConnect({ connectedProviders: ['claude'] }), false);
  assert.equal(shouldOfferPersonalConnect({ dismissConnectSuggestion: true }), false);
  assert.equal(shouldOfferPersonalConnect({ connectedProviders: ['cloud'] }), true);
});

test('registry assistant keeps FAB and personal connect offer without empty intro copy', () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const panel = readFileSync(join(here, '../components/RegistryAssistant.svelte'), 'utf8');
  const settings = readFileSync(join(here, '../../routes/assistant/settings/+page.svelte'), 'utf8');
  assert.match(panel, /ConnectPersonalProviders/);
  assert.match(panel, /assistant-fab/);
  assert.doesNotMatch(panel, /Ask me anything about the realms in the registry/);
  assert.match(panel, /class="assistant-input"/);
  assert.doesNotMatch(panel, /\bCloud\b/);
  assert.match(settings, /ConnectPersonalProviders/);
  assert.match(settings, /personal-assistants/);
});

test('English copy says AI agent, names no product and never says Cloud', () => {
  const assistant = en.assistant;
  const dashboard = en.dashboard;
  const blob = [
    assistant.connect_title,
    assistant.connect_lead,
    assistant.connect_section,
    assistant.connect_section_desc,
    assistant.connect_detail,
    assistant.connect_mark,
    assistant.connect_agent_step1,
    dashboard.connect_tab,
    ...Object.values(en.connectClaude || {}),
    ...Object.values(en.mcpConsent || {}),
  ].join('\n');
  assert.doesNotMatch(blob, PRODUCTS);
  assert.doesNotMatch(blob, /\bCloud\b/);
  assert.equal(dashboard.connect_tab, 'Connect an AI agent');
  assert.match(assistant.connect_title, /Connect your AI agent/);
  assert.match(assistant.connect_lead, /built-in helper/);
  assert.match(assistant.connect_lead, /MCP link/);
});

test('the connect screens default to no product name either', () => {
  const src = join(dirname(fileURLToPath(import.meta.url)), '../..');
  const files = [
    'lib/components/ConnectClaude.svelte',
    'lib/components/ConnectPersonalProviders.svelte',
    'routes/my-dashboard/+page.svelte',
    'routes/assistant/settings/+page.svelte',
    'routes/connect/authorize/+page.svelte',
  ];
  for (const file of files) {
    const text = readFileSync(join(src, file), 'utf8');
    const defaults = [...text.matchAll(/default:\s*(['"`])((?:\\.|(?!\1)[\s\S])*)\1/g)].map((m) => m[2]);
    assert.ok(defaults.length > 0, file);
    for (const d of defaults) assert.doesNotMatch(d, /ChatGPT|Claude|Grok/, `${file}: ${d}`);
  }
});
