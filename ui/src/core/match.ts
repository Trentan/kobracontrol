// Preset names as the slot cards show them: OrcaSlicer's internal name without the plugin bundle prefix
// ("_local/spooler/", "Spooler/") or the "@Printer" suffix. The internal name is never shown (owner rule).

/** "_local/spooler/3D Procer PLA Marrom terra @Snapmaker U1" -> "3D Procer PLA Marrom terra". */
export function presetLabel(name: string): string {
  const shown = name.replace(/^_local\/[^/]+\//, '').replace(/^spooler\//i, '').replace(/\s*@[^@]*$/, '').trim();
  return shown || name;
}

/** The name without a plugin bundle prefix, its "@Printer" suffix kept. */
function withPrinter(name: string): string {
  return name.replace(/^_local\/[^/]+\//, '').replace(/^spooler\//i, '').trim() || name;
}

/** The plugin a bundle name comes from, said plainly: "Spooler" for its bundle, else "". */
function source(name: string): string {
  return /^(_local\/spooler\/|spooler\/)/i.test(name) ? 'Spooler' : '';
}

/** Each name's label, unique and never the internal name (no "_local/<bundle>/"): names whose labels collide get the
 *  "@Printer" part back, then "(Spooler)" for Spooler's own, then a number. */
export function presetLabels(names: string[]): Map<string, string> {
  const unique = [...new Set(names)];
  const firstPass = new Map(unique.map(n => [n, presetLabel(n)]));
  const tally = (m: Map<string, string>) => {
    const c = new Map<string, number>();
    for (const l of m.values()) c.set(l, (c.get(l) ?? 0) + 1);
    return c;
  };
  let c = tally(firstPass);
  const second = new Map(unique.map(n => [n, c.get(firstPass.get(n)!)! > 1 ? withPrinter(n) : firstPass.get(n)!]));
  c = tally(second);
  const out = new Map<string, string>(), used = new Set<string>(), seen = new Map<string, number>();
  for (const n of unique) {
    let label = second.get(n)!;
    if (c.get(label)! > 1) {
      const from = source(n);
      const k = from ? 0 : (seen.get(label) ?? 0) + 1;   // the first of the others keeps the label
      if (!from) seen.set(label, k);
      label = from ? `${label} (${from})` : k > 1 ? `${label} (${k})` : label;
    }
    for (let i = 2; used.has(label); i++) label = `${second.get(n)!} (${i})`;
    used.add(label);
    out.set(n, label);
  }
  return new Map(names.map(n => [n, out.get(n)!]));
}
