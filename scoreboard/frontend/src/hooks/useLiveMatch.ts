import { useEffect, useRef, useState } from 'react'
import type { DartDetected, LiveMessage, MatchState, Throw, VisitCompleted } from '../types'
import { detectAchievement, type Achievement } from '../utils/achievements'

const WS_URL = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/live`

export interface EventLogEntry {
  id: number
  text: string
  isBust: boolean
  isCheckout: boolean
}

function toLogEntry(msg: VisitCompleted, nextId: number): EventLogEntry {
  const parts = [`${msg.player_name}: ${msg.visit_score} Punkte (${msg.darts_thrown} Darts)`]
  if (msg.is_bust) parts.push('BUST')
  if (msg.is_checkout) {
    const label = msg.mode === 'cricket' ? 'GESCHLOSSEN! Leg an' : 'CHECKOUT! Leg an'
    parts.push(`${label} ${msg.leg_winner}`)
  }
  return { id: nextId, text: parts.join(' — '), isBust: msg.is_bust, isCheckout: msg.is_checkout }
}

export interface Winner {
  name: string
  matchId: number | null
  sideIndex: number
}

const BANNER_MS = 4500
const DART_TOAST_MS = 1000

/** Erfolg des laufenden Besuchs (nur X01, kein Bust). `legDarts`: Darts pro
 * Seite im aktuellen Leg aus bereits abgeschlossenen Besuchen. */
function pendingAchievement(state: MatchState, legDarts: Record<number, number>): Achievement | null {
  if (state.mode !== 'x01' || state.bull_out) return null
  const side = state.sides[state.current_side_index]
  if (!side || side.bust_pending) return null
  const segments = state.current_throws.filter((t) => t !== null && !t.ignored).map((t) => t!.segment)
  return detectAchievement({
    segments,
    checkout: side.remaining === 0,
    startScore: state.start_score,
    legDarts: (legDarts[state.current_side_index] ?? 0) + segments.length,
  })
}

export function useLiveMatch() {
  const [state, setState] = useState<MatchState | null>(null)
  const [log, setLog] = useState<EventLogEntry[]>([])
  const [winner, setWinner] = useState<Winner | null>(null)
  const [achievement, setAchievement] = useState<(Achievement & { id: number }) | null>(null)
  // Wuerfe der letzten Aufnahme mit Darts: die Dartscheibe bleibt damit im
  // Siegerscreen stehen, obwohl der Commit die laufende Aufnahme leert.
  const [lastThrows, setLastThrows] = useState<(Throw | null)[] | null>(null)
  const [lastDart, setLastDart] = useState<DartDetected | null>(null)
  // Match-ID des zuletzt regulär beendeten Matches (für die Spielstatistik); `state.match_id` ist danach null.
  const [lastMatchId, setLastMatchId] = useState<number | null>(null)
  const lastKeyRef = useRef('')
  const legDartsRef = useRef<Record<number, number>>({})
  const matchIdRef = useRef<number | null>(null)
  const winnerShownRef = useRef(false)
  const idRef = useRef(0)
  const stateRef = useRef<MatchState | null>(null)

  useEffect(() => {
    let ws: WebSocket | null = null
    let closedByCleanup = false
    let retryDelay = 1000
    let retryTimer: ReturnType<typeof setTimeout>
    let bannerTimer: ReturnType<typeof setTimeout>
    let dartTimer: ReturnType<typeof setTimeout>

    function connect() {
      ws = new WebSocket(WS_URL)

      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data) as LiveMessage
        if (msg.type === 'match_state') {
          setState(msg)
          stateRef.current = msg
          if (msg.current_throws.some((t) => t !== null)) setLastThrows(msg.current_throws)
          // Fires the moment a checkout dart lands and would decide the
          // match - well before the reset event actually commits it, so
          // the celebration doesn't wait out the whole takeout sequence.
          // Recomputed on every snapshot, so a correction that turns a
          // misread "winning" dart into a non-checkout retracts it again,
          // and a correction that reveals a missed winning dart shows it.
          if (msg.provisional_winner) {
            setWinner({
              name: msg.provisional_winner.name,
              matchId: msg.match_id,
              sideIndex: msg.provisional_winner.side_index,
            })
            winnerShownRef.current = true
          } else if (msg.match_active) {
            setWinner(null)
            // Der an der Gewinner-Feier hängende Checkout-Erfolg geht mit ihr.
            if (winnerShownRef.current) {
              winnerShownRef.current = false
              setAchievement(null)
            }
          }
          // Erfolge (180, Ton, Checkouts ...): feuern, sobald der Wurf steckt,
          // einmal pro Besuch. Eine Korrektur, die den Erfolg entfallen lässt,
          // nimmt das Banner zurück, eine die ihn ändert, zeigt den neuen.
          if (msg.match_id !== matchIdRef.current) {
            matchIdRef.current = msg.match_id
            legDartsRef.current = {}
          }
          const found = pendingAchievement(msg, legDartsRef.current)
          const hasThrows = msg.current_throws.some((t) => t !== null && !t.ignored)
          if (found) {
            const key = `${found.kind}:${found.score}`
            if (key !== lastKeyRef.current) {
              lastKeyRef.current = key
              setAchievement({ ...found, id: idRef.current++ })
              clearTimeout(bannerTimer)
              // Bei Matchende bleibt der Checkout-Erfolg an der Gewinner-Feier stehen.
              if (!msg.provisional_winner) bannerTimer = setTimeout(() => setAchievement(null), BANNER_MS)
            }
          } else if (hasThrows) {
            lastKeyRef.current = ''
            clearTimeout(bannerTimer)
            setAchievement(null)
          } else {
            lastKeyRef.current = ''
          }
          retryDelay = 1000
        } else if (msg.type === 'dart_detected') {
          setLastDart(msg)
          clearTimeout(dartTimer)
          dartTimer = setTimeout(() => setLastDart(null), DART_TOAST_MS)
        } else if (msg.type === 'visit_completed') {
          const legDarts = legDartsRef.current
          legDarts[msg.side_index] = (legDarts[msg.side_index] ?? 0) + msg.darts_thrown
          setLog((prev) => [...prev.slice(-19), toLogEntry(msg, idRef.current++)])
        } else if (msg.type === 'leg_started') {
          legDartsRef.current = {}
          setLog((prev) => [
            ...prev.slice(-19),
            { id: idRef.current++, text: `Leg ${msg.leg_number} gestartet`, isBust: false, isCheckout: false },
          ])
        } else if (msg.type === 'bull_out_round' && msg.ties.length > 0) {
          const names = msg.ties.map((g) => g.map((i) => stateRef.current?.sides[i]?.name ?? '?').join(' und '))
          setLog((prev) => [
            ...prev.slice(-19),
            { id: idRef.current++, text: `Ausbullen: Gleichstand ${names.join('; ')} – neu werfen`, isBust: false, isCheckout: false },
          ])
        } else if (msg.type === 'bull_out_completed') {
          setLog((prev) => [
            ...prev.slice(-19),
            { id: idRef.current++, text: `Ausbullen: Reihenfolge ${msg.names.join(', ')}`, isBust: false, isCheckout: false },
          ])
        } else if (msg.type === 'match_completed') {
          setLastMatchId(msg.match_id)
          const name = stateRef.current?.sides[msg.winner_side_index]?.name ?? 'Unbekannt'
          setLog((prev) => [
            ...prev.slice(-19),
            { id: idRef.current++, text: `Match beendet – Sieger: ${name}`, isBust: false, isCheckout: true },
          ])
        }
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
      clearTimeout(bannerTimer)
      clearTimeout(dartTimer)
      ws?.close()
    }
  }, [])

  return { state, log, winner, achievement, lastThrows, lastDart, lastMatchId }
}
