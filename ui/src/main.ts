import './core/host';
import { createApp, watch } from 'vue';
import { installOrcaUI } from '@orca-plugins/ui-foundation/src';
import { boot } from './core/boot';
import { locale, setHostLanguage } from './core/i18n';
import { followHostTheme } from './core/theme';
import { primeVueOptions } from '@orca-plugins/ui-foundation/src';
import { PRIME_LOCALE } from './core/prime-locale';
import './styles.css';
import App from './App.vue';
import PrintApp from './print/PrintApp.vue';

document.body.classList.add('orca-ui');
setHostLanguage(boot.lang);
followHostTheme();
const app = createApp(boot.mode === 'print' ? PrintApp : App);
installOrcaUI(app, 'en', 'violet');
// PrimeVue's own labels (dialog close, select filter…) follow the page language too.
const prime = app.config.globalProperties.$primevue;
const english = { ...prime.config.locale };
watch(locale, l => {
  document.documentElement.lang = l;
  // The shared foundation carries PrimeVue's pt-BR labels; the other languages' are this page's own (core/prime-locale.ts).
  const own = l === 'en' ? {} : l === 'pt-BR' ? primeVueOptions(l).locale ?? {} : PRIME_LOCALE[l];
  // aria too, key by key: the page's own set names only a few, PrimeVue's English stands for the rest
  const aria = { ...(english.aria ?? {}), ...((own as { aria?: Record<string, string> }).aria ?? {}) };
  prime.config.locale = { ...english, ...own, aria } as NonNullable<typeof prime.config.locale>;
}, { immediate: true });
app.mount('#app');
