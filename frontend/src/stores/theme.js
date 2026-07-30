import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export const useThemeStore = defineStore('theme', () => {
  const saved = localStorage.getItem('theme-mode')
  const mode = ref(saved || 'dark')

  const isDark = computed(() => mode.value === 'dark')
  const isLight = computed(() => mode.value === 'light')

  function toggle() {
    mode.value = mode.value === 'dark' ? 'light' : 'dark'
    localStorage.setItem('theme-mode', mode.value)
    applyMode()
  }

  function applyMode() {
    document.documentElement.setAttribute('data-theme', mode.value)
    if (mode.value === 'dark') {
      document.documentElement.classList.add('theme-dark')
      document.documentElement.classList.remove('theme-light')
    } else {
      document.documentElement.classList.add('theme-light')
      document.documentElement.classList.remove('theme-dark')
    }
  }

  // 初始化
  applyMode()

  return { mode, isDark, isLight, toggle }
})
