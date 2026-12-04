// The accessible text of the status card's printer picture: each spool's colour and material, the feeding one named.
import { t, fmt } from './i18n';
import { colourName, type FigureSpool } from './figure';

const NAMES = { black: 'figure.colour.black', white: 'figure.colour.white', grey: 'figure.colour.grey', red: 'figure.colour.red',
  orange: 'figure.colour.orange', brown: 'figure.colour.brown', yellow: 'figure.colour.yellow', green: 'figure.colour.green',
  cyan: 'figure.colour.cyan', blue: 'figure.colour.blue', purple: 'figure.colour.purple', pink: 'figure.colour.pink' } as const;

export function spoolsLabel(spools: readonly FigureSpool[]): string {
  return t('figure.label', { slots: fmt.list(spools.map(sp => {
    if (sp.empty) return t('figure.slotEmpty', { n: sp.n });
    const name = colourName(sp.colors[0] ?? '');
    const colour = sp.colors.length > 1 ? t('figure.colour.multi') : name ? t(NAMES[name]) : t('figure.colour.unknown');
    const one = t('figure.slot', { n: sp.n, colour, material: sp.material }).replace(/\s+/g, ' ').trim();
    return sp.active ? t('figure.feeding', { slot: one }) : one;
  })) });
}
