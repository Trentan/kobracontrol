import { computed } from 'vue';
import * as bridge from '../core/bridge';
import { t } from '../core/i18n';
import type { OuiPrinterLabels } from '@orca-plugins/ui-foundation/src/components';
import type { SavedPrinter } from '../core/printers';
import { message } from '../core/tracker';
import { config } from './settings';
import { hello, s, tracker } from './store';

// The saved printers (Settings > Printers) and the one in use. Every change is saved at once; the tab then says hello
// again, so the dashboard, the camera, the slots and the controls are the new printer's.
export const printers = computed<SavedPrinter[]>(() => (Array.isArray(config.value?.settings.printers) ? config.value!.settings.printers : []));
export const activeId = computed<string>(() => String(config.value?.settings.active_printer ?? ''));
/** The printer used until now, kept as the first saved one when a second is added. */
export const current = computed(() => {
  const st = config.value?.settings ?? {}, address = String(s.info?.address ?? '');
  const cloud = st.cloud_enabled && st.cloud_printer ? String(st.cloud_printer) : '';
  return { name: String(st.printer_name || t('app.printer')), host: cloud ? '' : String(st.host || (address.startsWith('cloud:') ? '' : address)), cloud };
});

export async function savePrinters(list: SavedPrinter[], active: string, okText?: string): Promise<boolean> {
  try {
    await bridge.request({ type: 'save_settings', settings: { printers: list, active_printer: active } });
    if (okText) tracker.notify('success', okText);
    void hello();
    return true;
  } catch (e) {
    tracker.notify('error', t('settings.notSaved', { error: message(e) }));
    return false;
  }
}

/** The header's and Settings' "Use": this printer from now on (remembered). */
export function usePrinter(id: string): void {
  if (id && id !== activeId.value) void savePrinters(printers.value, id);
}

/** OuiPrinterList's and OuiPrinterSelect's strings in the page language. */
export const printerLabels = computed<OuiPrinterLabels>(() => ({ printer: t('pd.printerLabel'), inUse: t('printers.active'), use: t('printers.use'),
  rename: t('layout.apply'), remove: t('printers.remove'), removeTitle: t('printers.removeTitle'), cancel: t('common.cancel'),
  none: t('printers.none'), name: t('files.col.name'), namePlaceholder: t('app.printer'), address: t('conn.host'), addressPlaceholder: '192.168.1.60',
  add: t('printers.add') }));
