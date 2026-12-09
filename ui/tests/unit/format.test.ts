// Numbers, sizes, durations, dates, lists and plurals in each page language (core/format.ts with the real messages).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeFmt } from '../../src/core/format.ts';
import { interpolate, pluralKey } from '../../src/core/i18n-core.ts';
import { en, ptBR, type MessageKey } from '../../src/core/messages.ts';
import { es } from '../../src/core/locales/es.ts';
import { de } from '../../src/core/locales/de.ts';
import { zhCN } from '../../src/core/locales/zh-CN.ts';
import { pl } from '../../src/core/locales/pl.ts';
import { ru } from '../../src/core/locales/ru.ts';

const dicts = { en, 'pt-BR': ptBR, es, de, 'zh-CN': zhCN, pl, ru } as Record<string, Record<MessageKey, string>>;
const fmtFor = (l: string) => makeFmt(() => l, (k, p) => interpolate(dicts[l][k], p));
const nbsp = (s: string) => s.replace(/[  ]/g, ' ');

test('decimal and grouping separators follow the language', () => {
  assert.equal(fmtFor('en').number(1234.5, 1), '1,234.5');
  assert.equal(nbsp(fmtFor('pt-BR').number(1234.5, 1)), '1.234,5');
  assert.equal(nbsp(fmtFor('de').number(1234.5, 1)), '1.234,5');
  assert.equal(nbsp(fmtFor('es').number(21.5, 1)), '21,5');
  assert.equal(fmtFor('zh-CN').number(1234.5, 1), '1,234.5');
  assert.equal(nbsp(fmtFor('pl').number(21.5, 1)), '21,5');
  assert.equal(nbsp(fmtFor('pl').number(12345.5, 1)), '12 345,5');
  assert.equal(nbsp(fmtFor('ru').number(12345.5, 1)), '12 345,5');
  assert.equal(nbsp(fmtFor('de').grams(1234.4)), '1.234 g');
  assert.equal(nbsp(fmtFor('es').bytes(2_500_000)), '2,5 MB');
});

test('durations, percent, lists and label pairs use each language’s words and punctuation', () => {
  assert.equal(fmtFor('en').duration(3900), '1 h 5 min');
  assert.equal(fmtFor('de').duration(300), '5 min');
  assert.equal(fmtFor('zh-CN').duration(3900), '1 小时 5 分钟');
  assert.equal(fmtFor('zh-CN').percent(40), '40%');
  assert.equal(fmtFor('de').percent(40), '40 %');
  assert.equal(fmtFor('pl').percent(40), '40%');
  assert.equal(fmtFor('pl').duration(3900), '1 h 5 min');
  assert.equal(fmtFor('en').list(['A', 'B']), 'A, B');
  assert.equal(fmtFor('zh-CN').list(['A', 'B']), 'A、B');
  assert.equal(fmtFor('zh-CN').pair('喷嘴', '200'), '喷嘴：200');
  assert.equal(fmtFor('es').pair('Boquilla', '200'), 'Boquilla: 200');
});

test('dates follow the language order', () => {
  const at = Date.UTC(2026, 10, 16, 12, 0) / 1000;
  assert.match(fmtFor('de').dateTime(at), /16\.11\.26/);
  assert.match(fmtFor('es').dateTime(at), /16\/11\/26/);
  assert.match(fmtFor('zh-CN').dateTime(at), /2026\/11\/16/);
  assert.match(fmtFor('en').dateTime(at), /11\/16\/26/);
  // a narrow column: the time for today, the date alone for any other day
  assert.equal(fmtFor('en').when(at, at + 60), fmtFor('en').time(at));
  assert.equal(fmtFor('en').when(at, at + 3 * 86400), fmtFor('en').date(at));
  assert.match(fmtFor('de').date(at), /^16\.11\.26$/);
});

test('plural keys have both forms and pick by the language’s rule', () => {
  const bases = Object.keys(en).filter(k => k.endsWith('_one')).map(k => k.slice(0, -4));
  assert.ok(bases.length > 0);
  for (const [lang, dict] of Object.entries(dicts)) {
    const rules = new Intl.PluralRules(lang);
    for (const base of bases) {
      assert.ok(dict[`${base}_other` as MessageKey], `${lang} ${base}_other`);
      const one = interpolate(dict[`${base}_${rules.select(1) === 'one' ? 'one' : 'other'}` as MessageKey], { n: 1 });
      assert.ok(one, `${lang} ${base}`);
    }
  }
  assert.equal(new Intl.PluralRules('zh-CN').select(1), 'other');
  assert.equal(new Intl.PluralRules('de').select(1), 'one');
});

test('Polish plurals: one, few and many forms by Intl.PluralRules(\'pl\')', () => {
  const dict = pl as Record<string, string>;
  const say = (base: string, n: number) => interpolate(dict[pluralKey(dict, 'pl', base, n)], { n });
  assert.equal(say('videos.count', 1), '1 nagranie');
  assert.equal(say('videos.count', 2), '2 nagrania');
  assert.equal(say('videos.count', 5), '5 nagrań');
  assert.equal(say('videos.count', 12), '12 nagrań');
  assert.equal(say('videos.count', 22), '22 nagrania');
  assert.equal(say('usage.count', 0), '0 niepotwierdzonych zużyć');
  // other languages keep their one/other pair
  assert.equal(pluralKey(en as Record<string, string>, 'en', 'videos.count', 5), 'videos.count_other');
  assert.equal(pluralKey(de as Record<string, string>, 'de', 'videos.count', 1), 'videos.count_one');
  assert.equal(pluralKey(en as Record<string, string>, 'pt-BR', 'videos.count', 0), 'videos.count_other', 'Portuguese 0 is "one" by CLDR, but "_one" says 1');
});

test('Russian plurals: one, few and many forms by Intl.PluralRules(\'ru\')', () => {
  const dict = ru as Record<string, string>;
  const say = (base: string, n: number) => interpolate(dict[pluralKey(dict, 'ru', base, n)], { n });
  assert.equal(say('stock.groupCount', 1), '1 катушка');
  assert.equal(say('stock.groupCount', 2), '2 катушки');
  assert.equal(say('stock.groupCount', 5), '5 катушек');
  assert.equal(say('stock.groupCount', 11), '11 катушек');
  assert.equal(say('stock.groupCount', 21), '21 катушка');
  assert.equal(say('stock.groupCount', 22), '22 катушки');
  assert.equal(say('stock.groupCount', 0), '0 катушек');
  assert.equal(say('files.items', 21), '21 файл');
});

test('edges: unknown and odd values, sizes at each unit, ages across the minute and hour', () => {
  const f = fmtFor('en');
  assert.equal(f.grams(null), '? g');
  assert.equal(f.grams(undefined), '? g');
  assert.equal(f.grams(-0.4), '-0 g');
  assert.equal(f.bytes(null), '');
  assert.equal(f.bytes(0), '0 kB');
  assert.equal(f.bytes(1_500_000), '1.5 MB');
  assert.equal(f.bytes(2_500_000_000), '2.5 GB');
  assert.equal(f.duration(null), '—');
  assert.equal(f.duration(NaN), '—');
  assert.equal(f.duration(Infinity), '—');
  assert.equal(f.ago(null), '');
  assert.equal(f.ago(undefined), '');
  const now = 1_700_000_000;
  assert.equal(f.ago(now + 30, now), f.ago(now, now), 'a time in the future (clock skew) reads as now');
  assert.notEqual(f.ago(now - 59, now), f.ago(now - 61, now));
  assert.equal(f.ago(now - 7200, now), interpolate(en['age.at'], { time: f.time(now - 7200) }));
  assert.equal(f.when(now, now), f.time(now));
  assert.equal(f.when(now - 3 * 86400, now), f.date(now - 3 * 86400));
});
