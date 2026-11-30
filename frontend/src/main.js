import { createApp } from 'vue'
import { localeReady } from './i18n'

import './index.css'
import './model/theme'

const isHudMode =
  typeof window !== 'undefined' &&
  new URLSearchParams(window.location.search).get('hud') === '1'

if (isHudMode && typeof document !== 'undefined') {
  document.documentElement.classList.add('holo-hud-standalone')
  import('./components/player/HoloHudApp.vue').then(({ default: HoloHudApp }) => {
    createApp(HoloHudApp).mount('#app')
  })
} else {
  import('./model/heartbeat')
  Promise.all([
    import('./App.vue'),
    import('./router/index'),
    localeReady,
  ]).then(([{ default: App }, { default: router }]) => {
    createApp(App).use(router).mount('#app')
  })
}
