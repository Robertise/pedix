import { create } from 'zustand'
import { persist } from 'zustand/middleware'

/** First visit follows the operating system; after the user picks one, that choice is remembered. */
const systemTheme = () =>
  typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'

export const useThemeStore = create(
  persist(
    (set) => ({
      theme: systemTheme(), // 'light' | 'dark'
      setTheme: (theme) => set({ theme }),
      toggleTheme: () => set((state) => ({ theme: state.theme === 'light' ? 'dark' : 'light' })),
    }),
    {
      name: 'pedix-theme-storage',
    }
  )
)
