import { useSyncExternalStore } from 'react'
import { getCalibStatus, type CalibStatus } from '../api/boardApi'

// Kalibrier- und Kamerastatus des Erkennungsdienstes für den Hinweis-Badge. `null`: Dienst nicht erreichbar
// (z. B. Mock-Betrieb) - dann gibt es keinen Hinweis.
let current: CalibStatus | null = null
const listeners = new Set<() => void>()
const POLL_MS = 3000
let timer: ReturnType<typeof setInterval> | undefined

function publish(next: CalibStatus | null) {
  current = next
  listeners.forEach((l) => l())
}

function refresh() {
  getCalibStatus()
    .then(publish)
    .catch(() => publish(null))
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

export function useCalibStatus(): CalibStatus | null {
  return useSyncExternalStore(subscribe, () => current)
}
