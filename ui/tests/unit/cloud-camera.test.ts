// The cloud camera: a Stop whose leave() finishes after a newer Start never hides that Start's picture (review r3).
import { test } from 'node:test';
import assert from 'node:assert/strict';

(globalThis as any).window = globalThis;   // the class reads window.setTimeout / clearTimeout and window.isSecureContext
const { CloudCamera } = await import('../../src/core/cloudCamera.ts');

test("an older stop's late leave does not turn a newer start off", async () => {
  const states: string[] = [];
  const cam = new CloudCamera(() => null, { sdk: async () => ({ text: '', parts: 1 }), ticket: async () => ({ kind: 'none' }) },
    s => states.push(s));
  let release!: () => void;
  const slow = { removeAllListeners() {}, leave: () => new Promise<void>(r => { release = r; }) };
  (cam as any).client = slow;   // watching: Agora's leave() takes a while
  const stopping = cam.stop();   // left the Dashboard
  void cam.start();   // back before leave() finished (this web view has no WebRTC: it ends in 'error' at once)
  release();
  await stopping;
  assert.ok(!states.includes('off'), states.join());
});
