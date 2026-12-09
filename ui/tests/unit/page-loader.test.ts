// scripts/page-loader.js unpacks the page's script and runs it under the Device tab's nonce-only CSP (pagehost.CSP).
// Review r1: it copied the nonce through the .nonce property only, which Safari before 15.4 lacks, so the unpacked
// script ran with no nonce and was blocked. Here the DOM is a stub without that property.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { deflateRawSync } from 'node:zlib';
import vm from 'node:vm';

const loader = readFileSync(new URL('../../scripts/page-loader.js', import.meta.url), 'utf8');

function run(own: Record<string, string | undefined>, withProperty: boolean) {
  const added: { attrs: Record<string, string>; textContent: string; type: string }[] = [];
  const packed = deflateRawSync(Buffer.from('window.ran = true;')).toString('base64');
  const document = {
    getElementById: () => ({ textContent: packed }),
    querySelector: () => ({ ...(withProperty ? { nonce: own.nonce } : {}), getAttribute: (k: string) => own[k] ?? null }),
    createElement: () => {
      const el = { attrs: {} as Record<string, string>, textContent: '', type: '', setAttribute(k: string, v: string) { this.attrs[k] = v; } };
      added.push(el);
      return el;
    },
    head: { append: () => undefined },
    body: { append: (e: unknown) => { throw new Error('loader failed: ' + JSON.stringify(e)); } },
  };
  vm.runInNewContext(loader, { document, atob, TextDecoder, Uint8Array, Error });
  return added[0];
}

test('the nonce is copied as an attribute when the browser has no .nonce property (Safari 14)', () => {
  const script = run({ nonce: 'abc123' }, false);
  assert.equal(script.attrs.nonce, 'abc123');
  assert.equal(script.textContent, 'window.ran = true;');
});

test('the nonce comes from the property where the browser hides the attribute', () => {
  assert.equal(run({ nonce: 'xyz' }, true).attrs.nonce, 'xyz');
  assert.equal(run({}, true).attrs.nonce, undefined, 'no nonce: none set');
});
