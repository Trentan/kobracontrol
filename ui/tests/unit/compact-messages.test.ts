// The build's compactMessages (vite.config.ts) packs every language into English's key order: each language must still
// give every key the same text as its source file, English included.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import config from '../../vite.config.ts';

const core = fileURLToPath(new URL('../../src/core/', import.meta.url));
const files = [core + 'messages.ts', ...readdirSync(core + 'locales').filter(f => f.endsWith('.ts')).map(f => core + 'locales/' + f)];
const plugin = (config.plugins as { name: string; transform: (code: string, id: string) => Promise<{ code: string }> }[]).find(p => p?.name === 'compact-messages')!;
const load = (code: string) => import('data:text/javascript,' + encodeURIComponent(code));

test('every language resolves every key to its own text after compaction', async () => {
  const packedEn = (await load((await plugin.transform('', files[0])).code)).en as Record<string, string>;
  const source = await import(pathToFileURL(files[0]).href);
  assert.deepEqual(packedEn, source.en, 'English');
  let checked = 0;
  for (const file of files) {
    const src = await import(pathToFileURL(file).href) as Record<string, Record<string, string>>;
    const code = (await plugin.transform('', file)).code.replace(/^import \{ en \} from '[^']+';$/m, `const en = ${JSON.stringify(packedEn)};`);
    const packed = await load(code) as Record<string, Record<string, string>>;
    for (const [name, dict] of Object.entries(src)) {
      if (name === 'en' || typeof dict !== 'object') continue;
      assert.deepEqual(packed[name], dict, name);
      for (const key of Object.keys(source.en)) assert.equal(typeof packed[name][key], 'string', `${name} has ${key}`);
      checked++;
    }
  }
  assert.equal(checked, 6, 'pt-BR, de, es, pl, ru and zh-CN checked');
});
