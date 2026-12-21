import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const mapView = readFileSync(join(dirname(fileURLToPath(import.meta.url)), 'MapView.svelte'), 'utf8');

test('the globe turns by time, not by frame, at 0.72 degrees a second', () => {
  assert.match(mapView, /AUTO_ROTATE_DEG_PER_SECOND = 0\.72;/);
  assert.doesNotMatch(mapView, /DEG_PER_FRAME/);
  // each frame moves it by the time since the last one, capped so a hidden tab does not make it jump
  assert.match(mapView, /center\.lng \+ AUTO_ROTATE_DEG_PER_SECOND \* elapsed/);
  assert.match(mapView, /Math\.min\(\(now - lastRotateAt\) \/ 1000, AUTO_ROTATE_MAX_STEP_S\)/);
});
