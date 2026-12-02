<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue';
import { OuiBanner } from '@orca-plugins/ui-foundation/src/components';
import type { OuiIconData } from '@orca-plugins/ui-foundation/src/icons';
import { alerts } from '../core/dismissals';
import { t } from '../core/i18n';

// A page alert on one line (the foundation's compact OuiBanner): its title, then its text cut off with Details to read
// the rest, its actions and Close. One click on Close hides it for its dismissKey (what it is about: core/dismissals.ts),
// also across polls where its condition blinks off; a new or different condition shows again. An error starts opened,
// so what is wrong and what to do are read without a click; `keep` holds an informational alert closed for the session.
const props = withDefaults(defineProps<{ title: string; dismissKey: string; tone?: 'info' | 'warn' | 'error' | 'success' | 'neutral';
  icon?: OuiIconData; id?: string; show?: boolean; keep?: boolean }>(), { show: true });

const closed = ref(false);
watch(() => [props.show, props.dismissKey] as const, ([on, key], old) => {
  if (old && old[0] && old[1] !== key) alerts.gone(old[1]);   // another condition now: the old one went away
  if (on) alerts.back(key, props.keep ? Infinity : undefined); else alerts.gone(key);
  closed.value = alerts.isDismissed(key);
}, { immediate: true });
function close(): void {
  alerts.dismiss(props.dismissKey);
  closed.value = true;
}
onBeforeUnmount(() => {
  if (props.show) alerts.gone(props.dismissKey);   // unmounted (a finished command's alert): its condition is gone
});
</script>

<template>
  <OuiBanner :show="show && !closed" :id="id" :tone="tone" :icon="icon" :title="title" class="kc-alert" compact :expanded="tone === 'error'"
             :more-label="t('alert.more')" :less-label="t('alert.less')" dismissible :close-label="t('common.close')" @dismiss="close">
    <slot v-if="$slots.default" />
    <template v-if="$slots.actions" #actions><slot name="actions" /></template>
  </OuiBanner>
</template>
