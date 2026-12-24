import assert from 'node:assert/strict';
import test from 'node:test';
import { httpsHref, parseAssistantMarkdown } from './assistant-markdown.js';

const text = (t) => ({ type: 'text', text: t });
const line = (...spans) => ({ type: 'line', spans });

test('a link keeps its target only when it is an https: address', () => {
  assert.equal(httpsHref('https://gos.earth/r/syntropia'), 'https://gos.earth/r/syntropia');
  assert.equal(httpsHref('https://gos.earth/a?b=1&c="2"'), 'https://gos.earth/a?b=1&c=%222%22');
  for (const target of [
    'javascript:alert(1)',
    ' JaVaScRiPt:alert(1)',
    'java\tscript:alert(1)',
    'data:text/html,<script>alert(1)</script>',
    'vbscript:msgbox(1)',
    'http://gos.earth',
    '/r/syntropia',
    '//evil.example',
    'x" onmouseover="alert(1)',
  ]) {
    assert.equal(httpsHref(target), null, target);
  }
});

test('a link to anything but https: shows its words alone', () => {
  assert.deepEqual(parseAssistantMarkdown('see [the ballot](javascript:alert(1)) now'), [
    line(text('see '), text('the ballot'), text(') now')),
  ]);
  assert.deepEqual(parseAssistantMarkdown('[**vote**](x" onmouseover="alert(1))'), [
    line({ type: 'strong', spans: [text('vote')] }, text(')')),
  ]);
});

test('quotes and angle brackets stay text wherever they appear', () => {
  const blocks = parseAssistantMarkdown('<img src=x onerror="alert(1)"> **"a" & <b>** `<i>`');
  assert.deepEqual(blocks, [
    line(
      text('<img src=x onerror="alert(1)"> '),
      { type: 'strong', spans: [text('"a" & <b>')] },
      text(' '),
      { type: 'code', text: '<i>' }
    ),
  ]);
});

test('an answer reads into headings, list items, code, emphasis and https links', () => {
  const answer = [
    '## Your realms',
    '',
    'You have **2 realms** and *one* draft:',
    '- see [its page](https://staging.gos.earth/r/syntropia)',
    '1. Click **Join**',
    '```json',
    '{"slug": "syntropia"}',
    '```',
  ].join('\n');
  assert.deepEqual(parseAssistantMarkdown(answer), [
    { type: 'h2', spans: [text('Your realms')] },
    { type: 'break' },
    { type: 'break' },
    line(
      text('You have '),
      { type: 'strong', spans: [text('2 realms')] },
      text(' and '),
      { type: 'em', spans: [text('one')] },
      text(' draft:')
    ),
    { type: 'break' },
    {
      type: 'li',
      spans: [
        text('see '),
        { type: 'link', href: 'https://staging.gos.earth/r/syntropia', spans: [text('its page')] },
      ],
    },
    { type: 'break' },
    { type: 'li-num', spans: [text('Click '), { type: 'strong', spans: [text('Join')] }] },
    { type: 'break' },
    { type: 'pre', text: 'json\n{"slug": "syntropia"}\n' },
  ]);
});

test('a code block is shown as written, with no emphasis or links inside it', () => {
  assert.deepEqual(parseAssistantMarkdown('```\n- **a** [b](https://x.example)\n```'), [
    { type: 'pre', text: '\n- **a** [b](https://x.example)\n' },
  ]);
});

test('a heading or list marker counts only at the start of a line', () => {
  assert.deepEqual(parseAssistantMarkdown('a - b # c'), [line(text('a - b # c'))]);
  assert.deepEqual(parseAssistantMarkdown('```x```- b'), [{ type: 'pre', text: 'x' }, line(text('- b'))]);
});

test('an empty answer has no blocks', () => {
  assert.deepEqual(parseAssistantMarkdown(''), []);
  assert.deepEqual(parseAssistantMarkdown(undefined), []);
});
