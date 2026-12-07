import { test } from 'node:test';
import assert from 'node:assert/strict';
import { presetLabel, presetLabels } from '../../src/core/match.ts';

test('preset labels drop the bundle prefix and the printer suffix', () => {
  assert.equal(presetLabel('_local/spooler/3D Procer PLA Marrom terra @Snapmaker U1'), '3D Procer PLA Marrom terra');
  assert.equal(presetLabel('Spooler/eSUN PLA+ @Anycubic Kobra X 0.4 nozzle'), 'eSUN PLA+');
  assert.equal(presetLabel('Generic PLA @System'), 'Generic PLA');
  assert.equal(presetLabel('Generic PLA'), 'Generic PLA');
  assert.equal(presetLabel('@x'), '@x');
});

test('colliding labels stay clean and unique (Neon review #14: never the internal _local/ name)', () => {
  const m = presetLabels(['_local/spooler/A PLA @Anycubic Kobra X', 'A PLA', 'Generic PLA']);
  assert.deepEqual([...m.values()], ['A PLA @Anycubic Kobra X', 'A PLA', 'Generic PLA']);
  const same = presetLabels(['_local/spooler/B PETG @Anycubic Kobra X', 'B PETG @Anycubic Kobra X', '_local/other/B PETG @Anycubic Kobra X']);
  assert.deepEqual([...same.values()], ['B PETG @Anycubic Kobra X (Spooler)', 'B PETG @Anycubic Kobra X', 'B PETG @Anycubic Kobra X (2)']);
  for (const names of [['_local/spooler/A PLA @X', 'A PLA @X', 'Spooler/A PLA @X', 'A PLA'], ['x', 'x'], ['_local/spooler/@U1', '_local/foo']]) {
    const labels = [...presetLabels(names).values()];
    assert.ok(labels.every(l => !/_local\/|^spooler\//i.test(l)), labels.join(' | '));
    assert.equal(new Set(labels).size, new Set(names).size, labels.join(' | '));
  }
});
