import { useSyncExternalStore } from 'react'

export interface Settings {
  /** Globaler Schalter für alle Erfolge-Banner (180, Ton, Checkouts ...). */
  achievementsEnabled: boolean
  /** Debug-Modus: Live-Kamerabilder mit Overlay (Ringe, erkannte Spitzen) im Meldungs-Panel anzeigen. */
  debugCams: boolean
}

const KEY = 'settings'
const DEFAULTS: Settings = { achievementsEnabled: true, debugCams: false }

function load(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') }
  } catch {
    return DEFAULTS
  }
}

let current = load()
const listeners = new Set<() => void>()

export function updateSettings(patch: Partial<Settings>) {
  current = { ...current, ...patch }
  try {
    localStorage.setItem(KEY, JSON.stringify(current))
  } catch {
    // Speichern nicht möglich (z.B. privater Modus) - gilt nur für diese Sitzung
  }
  listeners.forEach((l) => l())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useSettings(): Settings {
  return useSyncExternalStore(subscribe, () => current)
}
