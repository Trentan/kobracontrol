<script setup lang="ts">
import { computed } from 'vue';
import type { FigureSpool, PrinterKind } from '../core/figure';
import { spoolsLabel } from '../core/figureLabel';

// The status card's picture of a printer other than the Kobra X: a line drawing of its kind (a bed slinger, an
// enclosed printer, else a neutral printer), its four print head slots as spools coloured like their slot cards, and
// the model's name. Drawn here, no photo: a few hundred bytes for every model instead of one image each.
const props = defineProps<{ kind: Exclude<PrinterKind, 'kobra-x'>; name: string; spools: FigureSpool[]; stale?: boolean }>();
const label = computed(() => (props.name ? `${props.name}. ` : '') + spoolsLabel(props.spools));
const reels = computed(() => props.spools.slice(0, 4).map((sp, i) => ({ sp, x: 27 + i * 22 })));
</script>

<template>
  <svg class="ksk" viewBox="0 0 120 132" role="img" :aria-label="label" :data-kind="kind" :data-stale="stale || undefined" data-test="printer-sketch">
    <g class="ksk-frame">
      <template v-if="kind === 'bed'">
        <path d="M24 108V22h72v86M24 60h72" />
        <rect x="52" y="53" width="16" height="15" rx="2" />
        <path d="M60 68v6M30 100h60" />
        <rect x="14" y="106" width="92" height="8" rx="2" />
      </template>
      <template v-else-if="kind === 'box'">
        <rect x="16" y="20" width="88" height="94" rx="5" />
        <rect x="25" y="30" width="70" height="66" rx="3" />
        <rect x="52" y="40" width="16" height="13" rx="2" />
        <path d="M25 44h70M60 53v6M32 88h56" />
      </template>
      <template v-else>
        <rect x="18" y="22" width="84" height="92" rx="12" />
        <path d="M60 58v14M50 58h20M34 96h52" />
      </template>
    </g>
    <g v-for="r in reels" :key="r.sp.n" class="ksk-reel" :data-figure-slot="r.sp.n" :data-empty="r.sp.empty || undefined"
       :data-active="(r.sp.active && !r.sp.empty) || undefined" :data-colors="r.sp.colors.join(' ') || undefined">
      <circle :cx="r.x" cy="10" r="8" :style="r.sp.empty ? undefined : { fill: r.sp.colors[0] ?? '#9aa1ab' }" />
    </g>
    <text x="60" y="128" class="ksk-name" data-test="printer-sketch-name">{{ name }}</text>
  </svg>
</template>

<style>
.ksk { display: block; flex: none; height: 66px; width: 60px; overflow: visible; color: var(--oui-muted); }
.ksk[data-stale] { filter: grayscale(.9); opacity: .7; }
.ksk-frame { fill: none; stroke: currentColor; stroke-width: 3; stroke-linecap: round; stroke-linejoin: round; }
.ksk-reel circle { stroke: currentColor; stroke-width: 1.5; fill: transparent; }
.ksk-reel[data-empty] circle { stroke-dasharray: 3 2; }
.ksk-reel[data-active] circle { stroke: var(--oui-primary-mark); stroke-width: 3; }
.ksk-name { font: 600 11px/1 var(--oui-font, sans-serif); fill: var(--oui-text); text-anchor: middle; }
</style>
