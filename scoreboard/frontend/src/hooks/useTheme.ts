import { useSyncExternalStore } from 'react'

// Gewähltes Theme, je Gerät in localStorage (Tablet und TV dürfen verschieden aussehen). Gesetzt als
// data-theme am <html>; index.html setzt es schon vor dem ersten Render (kein Aufblitzen) und kennt
// dieselben Ids. Tokens: index.css (dark/light) und themes/<id>/tokens.css, Layouts: themes/index.ts.
export const THEME_IDS = ['dark', 'light', 'retro', 'cyberpunk'] as const
export type ThemeId = (typeof THEME_IDS)[number]

const KEY = 'theme'

function isThemeId(v: unknown): v is ThemeId {
  return typeof v === 'string' && (THEME_IDS as readonly string[]).includes(v)
}

function initial(): ThemeId {
  const set = document.documentElement.dataset.theme
  return isThemeId(set) ? set : 'dark'
}

let current: ThemeId = initial()
const listeners = new Set<() => void>()

export function setTheme(next: ThemeId) {
  current = next
  document.documentElement.dataset.theme = next
  try {
    localStorage.setItem(KEY, next)
  } catch {
    // Speichern nicht möglich (z.B. privater Modus) - Theme gilt nur für diese Sitzung
  }
  listeners.forEach((l) => l())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useTheme(): ThemeId {
  return useSyncExternalStore(subscribe, () => current)
}
