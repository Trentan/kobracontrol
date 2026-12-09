// Settings > Printers: adding keeps the printer used until now, removing moves "in use", quick adds skip saved ones.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { addPrinter, cleanHost, hostKey, editPrinter, newId, quickAdds, removePrinter, type SavedPrinter } from '../../src/core/printers.ts';

const A: SavedPrinter = { id: 'a', name: 'Shop', host: '10.0.0.5', cloud: '' };
const B: SavedPrinter = { id: 'b', name: 'Desk', host: '10.0.0.6', cloud: '' };

test('the first add keeps the printer used until now, and it stays in use', () => {
  const r = addPrinter([], { name: 'Desk', host: '10.0.0.6', cloud: '' }, { name: 'Shop', host: '10.0.0.5', cloud: '' });
  assert.deepEqual(r.list.map(p => [p.name, p.host]), [['Shop', '10.0.0.5'], ['Desk', '10.0.0.6']]);
  assert.equal(r.active, r.list[0].id);
});

test('a first add with no printer found yet is the one in use', () => {
  const r = addPrinter([], { name: 'Desk', host: '10.0.0.6', cloud: '' }, { name: 'Kobra', host: '', cloud: '' });
  assert.deepEqual(r.list.map(p => p.host), ['10.0.0.6']);
  assert.equal(r.active, r.list[0].id);
});

test('a later add leaves the printer in use alone, and the same printer is not added twice', () => {
  const r = addPrinter([A], { name: 'Desk', host: '10.0.0.6', cloud: '' }, null);
  assert.equal(r.active, null);
  assert.equal(r.list.length, 2);
  assert.equal(addPrinter([A], { name: 'Again', host: '10.0.0.5', cloud: '' }, null).list.length, 1);
  assert.equal(addPrinter([A], { name: 'Cloud', host: '', cloud: '42' }, null).list.length, 2);
});

test('removing the printer in use moves it to the first one left', () => {
  assert.deepEqual(removePrinter([A, B], 'a', 'a'), { list: [B], active: 'b' });
  assert.deepEqual(removePrinter([A, B], 'a', 'b'), { list: [A], active: 'a' });
  assert.deepEqual(removePrinter([A], 'a', 'a'), { list: [], active: '' });
});

test('address clean-up, ids and quick adds', () => {
  assert.equal(cleanHost(' http://10.0.0.7:18910/info '), '10.0.0.7:18910');
  assert.match(newId([A]), /^[a-z0-9]+$/);
  let n = 0;
  assert.notEqual(newId([{ ...A, id: '000000' }], () => (n++ ? 0.5 : 0)), '000000');
  assert.deepEqual(quickAdds([{ host: '10.0.0.5', name: '', cloud: '' }, { host: '10.0.0.9', name: '', cloud: '' }], [A]).map(f => f.host), ['10.0.0.9']);
});

const C: SavedPrinter = { id: 'c', name: 'Garage', host: '', cloud: '42' };
const edited = (r: ReturnType<typeof editPrinter>) => ('list' in r ? r.list : r.error);

test('edit: name only, address only, both; the id and the printer in use stay', () => {
  assert.deepEqual(edited(editPrinter([A, B], 'b', { name: ' Desk   2 ', address: '10.0.0.6' })), [A, { ...B, name: 'Desk 2' }]);
  assert.deepEqual(edited(editPrinter([A, B], 'a', { name: 'Shop', address: 'http://10.0.0.50/' })), [{ ...A, host: '10.0.0.50' }, B]);
  assert.deepEqual(edited(editPrinter([A, B], 'a', { name: 'Big', address: '10.0.0.51' })), [{ ...A, name: 'Big', host: '10.0.0.51' }, B]);
  assert.deepEqual(edited(editPrinter([A, B], 'a', { name: '  ', address: '10.0.0.5' })), [A, B]);   // a blank name keeps the old one
});

test('edit: duplicate name, duplicate address and an empty address are refused', () => {
  assert.equal(edited(editPrinter([A, B], 'b', { name: 'shop', address: '10.0.0.6' })), 'name');
  assert.equal(edited(editPrinter([A, B], 'b', { name: 'Desk', address: '10.0.0.5' })), 'address');
  assert.equal(edited(editPrinter([A, B], 'b', { name: 'Desk', address: '  ' })), 'empty');
});

test('edit: a cloud printer keeps its cloud id, with or without an address', () => {
  assert.deepEqual(edited(editPrinter([A, C], 'c', { name: 'Shed', address: 'Anycubic Cloud' }, 'Anycubic Cloud')), [A, { ...C, name: 'Shed' }]);
  assert.deepEqual(edited(editPrinter([A, C], 'c', { name: 'Shed', address: '' }, 'Anycubic Cloud')), [A, { ...C, name: 'Shed' }]);
  assert.deepEqual(edited(editPrinter([A, C], 'c', { name: 'Garage', address: '10.0.0.9' }, 'Anycubic Cloud')), [A, { ...C, host: '10.0.0.9' }]);
});

test('an address saved on a cloud printer, or with a port, is the same printer (the plugin would drop the other)', () => {
  const P1: SavedPrinter = { id: 'p', name: 'Kobra 1', host: '10.0.0.50', cloud: '12345' };
  const P2: SavedPrinter = { id: 'q', name: 'Kobra 2', host: '10.0.0.51', cloud: '' };
  assert.equal(edited(editPrinter([P1, P2], 'q', { name: 'Kobra 2', address: '10.0.0.50' })), 'address');
  assert.equal(edited(editPrinter([A, B], 'b', { name: 'Desk', address: 'HTTP://10.0.0.5:7125/' })), 'address');
  assert.deepEqual(quickAdds([{ host: '10.0.0.50', name: '', cloud: '' }, { host: '10.0.0.5:80', name: '', cloud: '' }], [P1, A]), []);
  assert.equal(addPrinter([P1], { name: 'Again', host: '10.0.0.50', cloud: '' }, null).list.length, 1);
  assert.equal(hostKey(' "http://[FE80::1]:80/x"'), 'fe80::1');
  assert.equal(hostKey('fe80::1'), 'fe80::1');
});
