import { useEffect } from 'react'

/**
 * Hält den Bildschirm an, solange die Seite sichtbar ist (Screen Wake Lock API). Der Browser gibt die Sperre beim
 * Ausblenden des Tabs frei, deshalb wird sie beim Zurückkehren neu angefordert. Die API gibt es nur in sicheren
 * Kontexten (HTTPS oder localhost) und nicht in jedem Browser; sonst bleibt es wirkungslos.
 */
export function useWakeLock() {
  useEffect(() => {
    if (!('wakeLock' in navigator)) return
    let lock: WakeLockSentinel | null = null
    let cancelled = false

    async function acquire() {
      try {
        const next = await navigator.wakeLock.request('screen')
        if (cancelled) void next.release()
        else lock = next
      } catch {
        // abgelehnt (z. B. Energiesparmodus): beim nächsten Sichtbarwerden erneut versuchen
      }
    }
    function onVisible() {
      if (document.visibilityState === 'visible') void acquire()
    }

    void acquire()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      cancelled = true
      document.removeEventListener('visibilitychange', onVisible)
      void lock?.release()
    }
  }, [])
}
