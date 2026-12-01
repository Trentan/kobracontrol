<script setup lang="ts">
import { computed, ref } from 'vue';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import { OuiEmpty, OuiFormRow, OuiFormSection, OuiIcon, OuiStatus } from '@orca-plugins/ui-foundation/src/components';
import { check, plus, printer, rename as renameIcon, search, trash } from '@orca-plugins/ui-foundation/src/icons';
import { activeId, current, printers, savePrinters, usePrinter } from '../app/printers';
import { run, tracker } from '../app/store';
import { ask, prompt } from '../core/dialog';
import { t } from '../core/i18n';
import { MAX_PRINTERS, addPrinter, cleanHost, quickAdds, removePrinter, renamePrinter, type FoundPrinter } from '../core/printers';

// Settings > Printers: the printers Kobra Control can switch between. Empty, Kobra Control uses one printer, found by
// itself or set under Connection, as before. The first add keeps that printer too, so nothing is lost.
const name = ref(''), host = ref('');
const found = ref<FoundPrinter[] | null>(null);
const offers = computed(() => quickAdds(found.value ?? [], printers.value));
const full = computed(() => printers.value.length >= MAX_PRINTERS);
const shown = (p: { host: string; cloud: string }) => (p.cloud ? t('cloud.title') : p.host);

async function add(entry: { name: string; host: string; cloud: string }): Promise<void> {
  const { list, active } = addPrinter(printers.value, entry, current.value);
  if (list.length === printers.value.length) return;   // already saved
  if (await savePrinters(list, active ?? activeId.value, t('ok.settings'))) { name.value = ''; host.value = ''; }
}
function addTyped(): void {
  const address = cleanHost(host.value);
  if (address) void add({ name: name.value.trim() || t('app.printer'), host: address, cloud: '' });
}
async function rename(id: string, was: string): Promise<void> {
  const next = await prompt({ title: t('layout.apply'), text: '', yes: t('layout.apply'), no: t('common.cancel'),
    input: { label: t('files.col.name'), value: was } });
  if (next !== null && next.trim() && next.trim() !== was) void savePrinters(renamePrinter(printers.value, id, next), activeId.value);
}
async function remove(id: string, label: string): Promise<void> {
  if (!await ask({ title: t('printers.removeTitle', { name: label }), text: '', yes: t('printers.remove'), no: t('common.cancel'), danger: true })) return;
  const { list, active } = removePrinter(printers.value, activeId.value, id);
  void savePrinters(list, active);
}
async function look(): Promise<void> {
  const r = await run({ key: 'printers-found', label: t('printers.search'), cmd: 'printers_found', timeoutMs: 30000 });
  found.value = r.ok && Array.isArray(r.result) ? r.result : [];
}
</script>

<template>
  <OuiFormSection id="printers-h" :icon="printer" tone="cobalt" :title="t('printers.title')" :description="t('printers.help')">
    <ul v-if="printers.length" class="pr-list" role="list" data-test="printers">
      <li v-for="p in printers" :key="p.id" class="pr-row" :data-active="p.id === activeId || undefined" data-focus-key="printer-row">
        <span class="pr-id"><span class="oui-strong oui-truncate">{{ p.name }}</span><span class="oui-meta oui-mono oui-truncate">{{ shown(p) }}</span></span>
        <OuiStatus v-if="p.id === activeId" state="ok" variant="plain" data-test="printer-active">{{ t('printers.active') }}</OuiStatus>
        <Button v-else size="small" severity="secondary" :label="t('printers.use')" data-test="printer-use" @click="usePrinter(p.id)">
          <template #icon><OuiIcon :icon="check" :size="14" /></template></Button>
        <Button size="small" text rounded :aria-label="t('layout.apply') + ' ' + p.name" :title="t('layout.apply')" data-test="printer-rename" @click="rename(p.id, p.name)">
          <template #icon><OuiIcon :icon="renameIcon" :size="15" /></template></Button>
        <Button size="small" text rounded severity="danger" :aria-label="t('printers.remove') + ' ' + p.name" :title="t('printers.remove')" data-test="printer-remove" @click="remove(p.id, p.name)">
          <template #icon><OuiIcon :icon="trash" :size="15" /></template></Button>
      </li>
    </ul>
    <OuiEmpty v-else compact :title="t('printers.none')" />

    <form class="oui-formsection-rows" data-test="printer-add" @submit.prevent="addTyped">
      <OuiFormRow :label="t('files.col.name')" for="pr-name"><InputText id="pr-name" v-model="name" maxlength="56" :placeholder="t('app.printer')" :disabled="full" /></OuiFormRow>
      <OuiFormRow :label="t('conn.host')" for="pr-host">
        <InputText id="pr-host" v-model="host" class="oui-mono" placeholder="192.168.1.60" :disabled="full" />
        <Button type="submit" size="small" :label="t('printers.add')" :disabled="full || !cleanHost(host)" data-test="printer-add-btn">
          <template #icon><OuiIcon :icon="plus" :size="14" /></template></Button>
      </OuiFormRow>
    </form>

    <OuiFormRow :label="t('printers.found')" stacked>
      <Button size="small" severity="secondary" :label="t('printers.search')" :loading="tracker.isBusy('printers-found')" :disabled="full" data-test="printer-search" @click="look">
        <template #icon><OuiIcon :icon="search" :size="14" /></template></Button>
      <p v-if="found && !offers.length" class="oui-meta" role="status">{{ t('printers.foundNone') }}</p>
      <ul v-else-if="offers.length" class="pr-list" role="list" data-test="printer-offers">
        <li v-for="f in offers" :key="f.cloud || f.host" class="pr-row">
          <span class="pr-id"><span class="oui-strong oui-truncate">{{ f.name || t('app.printer') }}</span><span class="oui-meta oui-mono oui-truncate">{{ shown(f) }}</span></span>
          <Button size="small" severity="secondary" :label="t('printers.add')" :disabled="full" data-test="printer-offer-add" @click="add({ name: f.name || t('app.printer'), host: f.host, cloud: f.cloud })">
            <template #icon><OuiIcon :icon="plus" :size="14" /></template></Button>
        </li>
      </ul>
    </OuiFormRow>
  </OuiFormSection>
</template>

<style>
.pr-list { display: grid; margin: 0; padding: var(--oui-s2) var(--oui-s4) 0; list-style: none; }
.pr-row { display: flex; align-items: center; gap: var(--oui-s2); min-height: 48px; border-bottom: 1px solid var(--oui-border); }
.pr-row:last-child { border-bottom: 0; }
.pr-id { display: grid; flex: 1 1 auto; min-width: 0; }
</style>
