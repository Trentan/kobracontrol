<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import Button from 'primevue/button';
import InputText from 'primevue/inputtext';
import ToggleSwitch from 'primevue/toggleswitch';
import { OuiDisclosure, OuiFormRow, OuiFormSection, OuiIcon, OuiStatus } from '@orca-plugins/ui-foundation/src/components';
import { external, plus, refresh, user } from '@orca-plugins/ui-foundation/src/icons';
import { run, tracker } from '../app/store';
import { config, form } from '../app/settings';
import { activeId, current, printers as saved, reloadPrinters, savePrinters, usePrinter } from '../app/printers';
import { addPrinter } from '../core/printers';
import { t } from '../core/i18n';

// Anycubic Cloud (src/kobracontrol/cloud.py): off by default. The switch is saved like every other setting; the
// account (sign-in, printers) is only asked for once the plugin has it on. A pasted token is sent once and never kept.
// The account's printers are saved printers (Settings > Printers): the plugin adds each one once when it lists them,
// and the printer select at the top switches between them and the LAN ones alike.
// expired: the cloud ended the session and the stored sign-in could not renew it (signed_in is then false)
interface CloudState { enabled: boolean; signed_in: boolean; expired?: boolean; email: string; slicer_log: boolean }
interface CloudPrinter { id: string; name: string; model: string; online: boolean; printing: boolean }

const enabled = computed(() => config.value?.settings.cloud_enabled === true);
const state = ref<CloudState | null>(null);
const printers = ref<CloudPrinter[] | null>(null);
const failed = ref(false);   // the last read of the printers failed (the toast says why): not "Loading" forever
const token = ref('');
const on = computed(() => form.cloud && enabled.value);
const chip = computed(() => (!enabled.value ? 'idle' : state.value?.signed_in ? 'ok' : 'warn'));
const chipText = computed(() => t(!enabled.value ? 'cloud.chip.off' : state.value?.signed_in ? 'cloud.chip.on'
  : state.value?.expired ? 'cloud.chip.expired' : 'cloud.chip.signedOut'));
/** The saved printer of an account printer; none when the user removed it from Settings > Printers. */
const savedOf = (id: string) => saved.value.find(p => p.cloud === id);

async function loadPrinters(): Promise<void> {
  failed.value = false;
  const r = await run({ key: 'cloud-printers', label: t('cloud.act.printers'), cmd: 'cloud_printers', timeoutMs: 30000 });
  failed.value = !r.ok;
  if (!r.ok) { void refreshState(); return; }   // a session that could not be renewed shows as expired
  printers.value = Array.isArray(r.result) ? r.result : [];
  await reloadPrinters();   // the plugin saved the account's new printers while listing them
}
async function refreshState(): Promise<void> {
  const r = await run({ key: 'cloud-state', label: t('cloud.title'), cmd: 'cloud_state', quiet: true });
  if (r.ok && enabled.value && r.result) state.value = r.result;
}
async function loadState(): Promise<void> {
  const r = await run({ key: 'cloud-state', label: t('cloud.title'), cmd: 'cloud_state', quiet: true });
  if (!r.ok || !enabled.value) return;
  state.value = r.result;
  if (r.result?.signed_in) void loadPrinters();
}
watch(enabled, now => { state.value = null; printers.value = null; if (now) void loadState(); }, { immediate: true });

function signedIn(email: string): void {
  state.value = { ...(state.value as CloudState), signed_in: true, expired: false, email };
  tracker.notify('success', t('cloud.signedInOk', { email }));
  void loadPrinters();
}
async function find(): Promise<void> {
  const r = await run({ key: 'cloud-sign-in', label: t('cloud.act.signIn'), cmd: 'cloud_find', timeoutMs: 60000 });
  if (r.ok) signedIn(r.result?.email ?? '');
}
async function signIn(): Promise<void> {
  const value = token.value.trim();
  token.value = '';   // never shown again, also when the sign-in fails
  if (!value) return;
  const r = await run({ key: 'cloud-sign-in', label: t('cloud.act.signIn'), cmd: 'cloud_sign_in', args: { token: value }, timeoutMs: 60000 });
  if (r.ok) signedIn(r.result?.email ?? '');
}
async function signOut(): Promise<void> {
  const r = await run({ key: 'cloud-sign-out', label: t('cloud.act.signOut'), cmd: 'cloud_sign_out', okText: t('cloud.signedOutOk') });
  if (!r.ok) return;
  state.value = { ...(state.value as CloudState), signed_in: false, email: '' };
  printers.value = null;
}
/** An account printer removed from Settings > Printers comes back with Add; it is in use at once. */
function add(p: CloudPrinter): void {
  const { list } = addPrinter(saved.value, { name: p.name || p.model || t('app.printer'), host: '', cloud: p.id }, current.value);
  const added = list.find(x => x.cloud === p.id);
  if (added) void savePrinters(list, added.id, t('ok.settings'));
}
</script>

<template>
  <OuiFormSection id="cloud-h" :icon="external" tone="teal" :title="t('cloud.title')" :description="t('cloud.help')">
    <template #status><OuiStatus :state="chip" data-test="cloud-chip">{{ chipText }}</OuiStatus></template>
    <OuiDisclosure class="cs-more" :title="t('cloud.more')" data-test="cloud-more">
      <p class="oui-meta">{{ t('cloud.moreText') }}</p>
    </OuiDisclosure>
    <OuiFormRow :label="t('cloud.enable')" for="c-cloud" :hint="t('cloud.enableHint')">
      <ToggleSwitch v-model="form.cloud" input-id="c-cloud" data-test="cloud-enable" />
    </OuiFormRow>

    <template v-if="on">
      <OuiFormRow v-if="!state" :label="t('cloud.account')">
        <span class="oui-muted" role="status">{{ t('cloud.checking') }}</span>
      </OuiFormRow>
      <OuiFormRow v-else-if="state.signed_in" :label="t('cloud.account')">
        <span role="status" data-test="cloud-email">{{ t('cloud.signedIn', { email: state.email }) }}</span>
        <Button size="small" severity="secondary" :label="t('cloud.signOut')" :loading="tracker.isBusy('cloud-sign-out')" data-test="cloud-sign-out" @click="signOut" />
      </OuiFormRow>
      <OuiFormRow v-else :label="t('cloud.account')" stacked>
        <div class="oui-stack cs-grow" data-test="cloud-sign-in">
          <div>
            <Button :label="t('cloud.find')" :disabled="!state.slicer_log" :loading="tracker.isBusy('cloud-sign-in')" aria-describedby="c-cloud-find-hint"
                    data-test="cloud-find" @click="find"><template #icon><OuiIcon :icon="user" :size="14" /></template></Button>
            <p id="c-cloud-find-hint" class="oui-meta cs-hint">{{ state.slicer_log ? t('cloud.findHint') : t('cloud.noSlicer') }}</p>
          </div>
          <OuiDisclosure :title="t('cloud.paste')" data-test="cloud-paste">
            <form class="cs-row" @submit.prevent="signIn">
              <InputText v-model="token" type="password" autocomplete="off" spellcheck="false" class="oui-mono cs-grow" :aria-label="t('cloud.token')"
                         aria-describedby="c-cloud-token-hint" data-test="cloud-token" />
              <Button type="submit" size="small" :label="t('cloud.signIn')" :disabled="!token.trim()" :loading="tracker.isBusy('cloud-sign-in')" data-test="cloud-token-sign-in" />
            </form>
            <p id="c-cloud-token-hint" class="oui-meta">{{ t('cloud.tokenHint') }}</p>
          </OuiDisclosure>
        </div>
      </OuiFormRow>

      <OuiFormRow v-if="state?.signed_in" :label="t('cloud.printers')" stacked>
        <div class="oui-stack cs-grow">
          <div class="cs-row">
            <span class="oui-meta cs-grow" role="status">{{ printers === null ? t(failed ? 'cloud.failed' : 'cloud.loading') : !printers.length ? t('cloud.none') : '' }}</span>
            <Button size="small" severity="secondary" text :label="t('cloud.refresh')" :loading="tracker.isBusy('cloud-printers')" data-test="cloud-refresh" @click="loadPrinters">
              <template #icon><OuiIcon :icon="refresh" :size="14" /></template></Button>
          </div>
          <ul v-if="printers?.length" class="cs-list" role="list" data-test="cloud-printers">
            <li v-for="p in printers" :key="p.id" class="cs-printer" :data-printer="p.id">
              <span class="cs-grow"><strong>{{ p.name || p.id }}</strong><span class="oui-meta"> · {{ p.model }}</span></span>
              <OuiStatus :state="p.online ? 'ok' : 'offline'" variant="plain">{{ t(p.online ? 'cloud.online' : 'cloud.offline') }}</OuiStatus>
              <OuiStatus v-if="p.printing" state="busy" variant="plain">{{ t('cloud.printing') }}</OuiStatus>
              <OuiStatus v-if="savedOf(p.id)?.id === activeId" state="ok" data-test="cloud-in-use">{{ t('cloud.inUse') }}</OuiStatus>
              <Button v-else-if="savedOf(p.id)" size="small" severity="secondary" :label="t('cloud.use')" data-test="cloud-use" @click="usePrinter(savedOf(p.id)!.id)" />
              <Button v-else size="small" severity="secondary" :label="t('printers.add')" data-test="cloud-add" @click="add(p)">
                <template #icon><OuiIcon :icon="plus" :size="14" /></template></Button>
            </li>
          </ul>
          <p class="oui-meta">{{ t('cloud.note') }}</p>
        </div>
      </OuiFormRow>
    </template>
  </OuiFormSection>
</template>

<style>
.cs-more { padding: var(--oui-s2) var(--oui-s4) var(--oui-s3); }
.cs-grow { flex: 1 1 12rem; min-width: 0; }
.cs-row { display: flex; flex-wrap: wrap; gap: var(--oui-s2); align-items: center; }
.cs-hint { margin-top: var(--oui-s1); }
.cs-list { display: grid; margin: 0; padding: 0; list-style: none; border: 1px solid var(--oui-border); border-radius: var(--oui-radius); }
.cs-printer { display: flex; flex-wrap: wrap; align-items: center; gap: var(--oui-s2) var(--oui-s3); padding: var(--oui-s2) var(--oui-s3); min-height: 44px; }
.cs-printer + .cs-printer { border-top: 1px solid var(--oui-border); }
</style>
