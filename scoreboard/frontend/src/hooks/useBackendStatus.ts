import { useEffect, useState } from 'react'
import { getLiveState } from '../api/client'
import type { MatchState } from '../types'

export type BackendStatus =
  | 'connecting'
  | 'online'
  | 'board-offline'
  | 'board-stopped'
  | 'board-changing'
  | 'offline'

const POLL_MS = 5000
const TIMEOUT_MS = 4000

function toStatus(state: MatchState): BackendStatus {
  if (!state.connected) return 'board-offline'
  if (state.board_state === 'stopped') return 'board-stopped'
  if (state.board_state === 'stopping' || state.board_state === 'starting') return 'board-changing'
  return 'online'
}

/** Fragt regelmäßig den Live-Endpoint des Backends ab. `offline`: Backend nicht
 * erreichbar (Timeout/Fehler), `board-offline`: Backend läuft, hat aber keine
 * Verbindung zum Board-Dienst; `board-stopped`/`board-changing`:
 * Dienst beendet bzw. startet/stoppt gerade. */
export function useBackendStatus(): BackendStatus {
  const [status, setStatus] = useState<BackendStatus>('connecting')

  useEffect(() => {
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>

    async function poll() {
      const controller = new AbortController()
      const abortTimer = setTimeout(() => controller.abort(), TIMEOUT_MS)
      try {
        const state = await getLiveState(controller.signal)
        if (!cancelled) setStatus(toStatus(state))
      } catch {
        if (!cancelled) setStatus('offline')
      } finally {
        clearTimeout(abortTimer)
        if (!cancelled) timer = setTimeout(poll, POLL_MS)
      }
    }

    poll()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [])

  return status
}
