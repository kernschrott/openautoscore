import { useEffect, useState } from 'react'
import type { DartDetected, LiveMessage } from '../types'

const WS_URL = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/live`
const DART_TOAST_MS = 1000

/** Zuletzt erkannter Dart (Detection-Check) für Seiten ohne eigene Live-Verbindung.
 * Hält nur bei `enabled` eine WebSocket-Verbindung offen und blendet den Dart
 * nach ca. 1 s wieder aus. */
export function useDartDetected(enabled: boolean): DartDetected | null {
  const [lastDart, setLastDart] = useState<DartDetected | null>(null)

  useEffect(() => {
    if (!enabled) return
    let ws: WebSocket | null = null
    let closedByCleanup = false
    let retryDelay = 1000
    let retryTimer: ReturnType<typeof setTimeout>
    let dartTimer: ReturnType<typeof setTimeout>

    function connect() {
      ws = new WebSocket(WS_URL)
      ws.onmessage = (ev) => {
        retryDelay = 1000
        const msg = JSON.parse(ev.data) as LiveMessage
        if (msg.type !== 'dart_detected') return
        setLastDart(msg)
        clearTimeout(dartTimer)
        dartTimer = setTimeout(() => setLastDart(null), DART_TOAST_MS)
      }
      ws.onclose = () => {
        if (closedByCleanup) return
        retryTimer = setTimeout(connect, retryDelay)
        retryDelay = Math.min(retryDelay * 2, 10000)
      }
      ws.onerror = () => ws?.close()
    }

    connect()
    return () => {
      closedByCleanup = true
      clearTimeout(retryTimer)
      clearTimeout(dartTimer)
      ws?.close()
      setLastDart(null)
    }
  }, [enabled])

  return lastDart
}
