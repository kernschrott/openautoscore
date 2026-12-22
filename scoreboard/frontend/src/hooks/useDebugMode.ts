import { useSyncExternalStore } from 'react'
import { getDebug, setDebug, type DebugState } from '../api/boardApi'

// Debug-Modus des Erkennungsdienstes (schreibt Journal und Bilder korrigierter Darts mit). Gemeinsamer Zustand für
// Einstellungen und Hinweis im Spiel. `null`: Dienst nicht erreichbar (z. B. Mock-Betrieb) - dann gibt es den Schalter nicht.
let current: DebugState | null = null
const listeners = new Set<() => void>()
const POLL_MS = 15000
let timer: ReturnType<typeof setInterval> | undefined

function publish(next: DebugState | null) {
  current = next
  listeners.forEach((l) => l())
}

function refresh() {
  getDebug()
    .then(publish)
    .catch(() => publish(null))
}

export async function toggleDebug(enabled: boolean): Promise<void> {
  publish(await setDebug(enabled))
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  if (listeners.size === 1) {
    refresh()
    timer = setInterval(refresh, POLL_MS)
  }
  return () => {
    listeners.delete(listener)
    if (listeners.size === 0) clearInterval(timer)
  }
}

export function useDebugMode(): DebugState | null {
  return useSyncExternalStore(subscribe, () => current)
}
