/**
 * Mounts the real AssistantMarkdown component in a DOM (happy-dom): an answer looks as it did when it was drawn
 * from an HTML string, and what the model writes stays text. Vite resolves `$lib`; Svelte's compiler builds the
 * browser version of each component.
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Window } from 'happy-dom';
import { compile } from 'svelte/compiler';
import { createServer } from 'vite';

const here = dirname(fileURLToPath(import.meta.url));
const frontendRoot = join(here, '../../..');

function svelteForTheBrowser() {
  return {
    name: 'svelte-for-the-browser',
    enforce: 'pre',
    transform(code, id) {
      if (!id.endsWith('.svelte')) return null;
      return compile(code, { filename: id, generate: 'dom', css: 'none' }).js;
    },
  };
}

async function mountAnswers(t) {
  const window = new Window({ url: 'https://gos.earth/' });
  const saved = Object.getOwnPropertyDescriptor(globalThis, 'document');
  Object.defineProperty(globalThis, 'document', { value: window.document, configurable: true, writable: true });
  const server = await createServer({
    configFile: false,
    root: frontendRoot,
    logLevel: 'silent',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
    resolve: { alias: [{ find: '$lib', replacement: join(frontendRoot, 'src/lib') }] },
    plugins: [svelteForTheBrowser()],
  });
  const { default: AssistantMarkdown } = await server.ssrLoadModule('/src/lib/components/AssistantMarkdown.svelte');
  const mounted = [];
  t.after(async () => {
    for (const component of mounted) component.$destroy();
    await server.close();
    window.close();
    if (saved) Object.defineProperty(globalThis, 'document', saved);
    else delete globalThis.document;
  });
  return (text) => {
    const target = window.document.createElement('div');
    mounted.push(new AssistantMarkdown({ target, props: { text } }));
    return target;
  };
}

const ANSWER = [
  '## Your realms',
  '',
  'You have **2 realms** and *one* draft:',
  '',
  '- **Syntropia**: live, see [its page](https://staging.gos.earth/r/syntropia)',
  '- `demo-realm`: in setup',
  '',
  '1. Open the realm',
  '2. Click **Join**',
  '',
  '```json',
  '{"slug": "syntropia"}',
  '```',
  '',
  '### Next',
  'Ask me to `deploy` another, or read [the guide](https://gos.earth/docs/a_b?x=1&y=2).',
].join('\n');

/**
 * What the HTML-string renderer gave for ANSWER, element for element. The one difference: the code block holds its
 * newlines as text instead of `<br>`, which a `<pre>` shows the same way.
 */
const ANSWER_HTML =
  '<h2 class="md-h2">Your realms</h2><br><br>You have <strong>2 realms</strong> and <em>one</em> draft:<br><br>' +
  '<li class="md-li"><strong>Syntropia</strong>: live, see <a href="https://staging.gos.earth/r/syntropia" ' +
  'class="md-link" target="_blank" rel="noopener noreferrer">its page</a></li><br>' +
  '<li class="md-li"><code class="md-code">demo-realm</code>: in setup</li><br><br>' +
  '<li class="md-li-num">Open the realm</li><br><li class="md-li-num">Click <strong>Join</strong></li><br><br>' +
  '<pre class="md-pre"><code>json\n{"slug": "syntropia"}\n</code></pre><br><br><h3 class="md-h3">Next</h3><br>' +
  'Ask me to <code class="md-code">deploy</code> another, or read <a href="https://gos.earth/docs/a_b?x=1&amp;y=2" ' +
  'class="md-link" target="_blank" rel="noopener noreferrer">the guide</a>.';

test('an answer is drawn with the same headings, lists, code, emphasis and links as before', async (t) => {
  const render = await mountAnswers(t);
  assert.equal(render(ANSWER).innerHTML, ANSWER_HTML);
});

test('no link the model writes gives the page an attribute or a script address', async (t) => {
  const render = await mountAnswers(t);
  const answer = render(
    [
      '[Open the ballot](x" style="position:fixed;inset:0" onmouseover="location=\'javascript:alert(1)\')',
      "[single](x' onfocus='alert(1))",
      '[run](javascript:alert(document.domain))',
      '[page](data:text/html,<script>alert(1)</script>)',
      '[plain](http://gos.earth)',
      '<img src=x onerror=alert(1)> <script>alert(1)</script>',
    ].join('\n')
  );
  const elements = [...answer.querySelectorAll('*')];
  assert.deepEqual(
    elements.filter((el) => el.tagName !== 'BR').map((el) => el.tagName),
    [],
    'every piece stays text'
  );
  // A link to anything but https: shows its words alone; one with a space in its address is no link at all.
  assert.equal(
    answer.textContent,
    '[Open the ballot](x" style="position:fixed;inset:0" onmouseover="location=\'javascript:alert(1)\')' +
      "[single](x' onfocus='alert(1))runpageplain<img src=x onerror=alert(1)> <script>alert(1)</script>"
  );
});

test('an https link opens in a new tab with its address as written', async (t) => {
  const render = await mountAnswers(t);
  const link = render('[gos](https://gos.earth/r/a?q="b"&c=1)').querySelector('a');
  assert.equal(link.getAttribute('href'), 'https://gos.earth/r/a?q=%22b%22&c=1');
  assert.equal(link.getAttribute('target'), '_blank');
  assert.equal(link.getAttribute('rel'), 'noopener noreferrer');
  assert.deepEqual(link.getAttributeNames().sort(), ['class', 'href', 'rel', 'target']);
});
