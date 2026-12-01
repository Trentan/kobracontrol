// Settings > Printers as the plugin stores it (settings.py clean_printers): [{id, name, host, cloud}], one in use
// (active_printer). An empty list is one printer, as before: the address and name under Connection. Pure functions only.
export interface SavedPrinter { id: string; name: string; host: string; cloud: string }
export interface FoundPrinter { host: string; name: string; cloud: string }
export const MAX_PRINTERS = 16;

/** A short id no saved printer has yet (letters and digits: the plugin refuses anything else). */
export function newId(list: SavedPrinter[], random: () => number = Math.random): string {
  for (;;) {
    const id = Math.floor(random() * 36 ** 6).toString(36).padStart(6, '0');
    if (!list.some(p => p.id === id)) return id;
  }
}

/** The address as stored: no spaces, no scheme or path ("http://10.0.0.5/x" -> "10.0.0.5"). */
export function cleanHost(text: string): string {
  return text.trim().replace(/^[a-z]+:\/\//i, '').split('/')[0].replace(/\s+/g, '');
}

/** Same printer: the same cloud printer, else the same address. */
export const samePrinter = (a: { host: string; cloud: string }, b: { host: string; cloud: string }) =>
  a.cloud ? a.cloud === b.cloud : !b.cloud && !!a.host && a.host.toLowerCase() === b.host.toLowerCase();

/** The list with entry added. The first add also keeps the printer used until now (current), and it stays in use. */
export function addPrinter(list: SavedPrinter[], entry: Omit<SavedPrinter, 'id'>, current: Omit<SavedPrinter, 'id'> | null)
  : { list: SavedPrinter[]; active: string | null } {
  let out = [...list], active: string | null = null;
  if (!out.length && current && (current.host || current.cloud) && !samePrinter(current, entry)) {
    const first = { ...current, id: newId(out) };
    out = [first];
    active = first.id;
  }
  if (out.some(p => samePrinter(p, entry))) return { list: out, active };
  const added = { ...entry, id: newId(out) };
  return { list: [...out, added], active: active ?? (list.length ? null : added.id) };
}

/** The list without id; the printer in use moves to the first one left ('' when none is left). */
export function removePrinter(list: SavedPrinter[], active: string, id: string): { list: SavedPrinter[]; active: string } {
  const out = list.filter(p => p.id !== id);
  return { list: out, active: active === id || !out.some(p => p.id === active) ? out[0]?.id ?? '' : active };
}

export const renamePrinter = (list: SavedPrinter[], id: string, name: string): SavedPrinter[] =>
  list.map(p => (p.id === id ? { ...p, name: name.replace(/\s+/g, ' ').trim() || p.name } : p));

/** What the network and the cloud found that is not saved yet. */
export const quickAdds = (found: FoundPrinter[], list: SavedPrinter[]): FoundPrinter[] =>
  found.filter(f => !list.some(p => samePrinter(p, f)));
