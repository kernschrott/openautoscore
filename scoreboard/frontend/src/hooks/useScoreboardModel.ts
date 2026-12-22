import { useState } from 'react'
import { commitTakeout, correctThrow } from '../api/client'
import type { MatchState, SideState } from '../types'
import { segmentValue, suggestCheckout } from '../utils/checkout'
import type { BoardHit } from '../utils/dartboard'

export const DARTS_PER_VISIT = 3

/** Alles, was das Live-Scoreboard weiß und tut, ohne Markup. Jedes Theme-Layout rendert daraus
 * seine eigene Ansicht (themes/), die Spiellogik bleibt so an einer Stelle. */
export function useScoreboardModel(state: MatchState) {
  const [editingIndex, setEditingIndex] = useState<number | null>(null)
  const [pickerError, setPickerError] = useState<string | null>(null)
  const [selectedDartRaw, setSelectedDart] = useState<number | null>(null)
  const [boardHint, setBoardHint] = useState<string | null>(null)
  const [committing, setCommitting] = useState(false)
  const [commitError, setCommitError] = useState<string | null>(null)
  // Zoom von Hand umgeschaltet (null = automatisch: bei 3 Darts oder Takeout).
  const [zoomOverride, setZoomOverride] = useState<boolean | null>(null)

  // Auswahl verfällt, sobald der Dart nicht mehr da ist (neue Aufnahme). Der State muss
  // zurückgesetzt werden, sonst ist die Auswahl in der nächsten Runde wieder aktiv, sobald
  // dieser Slot erneut belegt ist. Sinkt die Dartzahl, beginnt eine neue Aufnahme.
  const throwCount = state.current_throws.filter((t) => t !== null).length
  const [prevThrowCount, setPrevThrowCount] = useState(throwCount)
  if (throwCount !== prevThrowCount) {
    setPrevThrowCount(throwCount)
    if (throwCount < prevThrowCount) {
      setSelectedDart(null)
      setZoomOverride(null)
      if (throwCount === 0) setBoardHint(null)
    }
  }
  const selectedDart =
    selectedDartRaw !== null && state.current_throws[selectedDartRaw] ? selectedDartRaw : null

  const currentSide = state.sides[state.current_side_index]
  const currentParticipant = currentSide?.participants[state.current_slot_index]
  // Summe der laufenden Aufnahme (x01); bei Bust zählt sie nichts.
  const visitSum = currentSide?.bust_pending
    ? 0
    : state.current_throws.reduce((sum, t) => (t && !t.ignored ? sum + segmentValue(t.segment) : sum), 0)

  // Zwei-Seiten-x01 ("Duell"): eigenes Layout. Cricket, Training und 3-4 Seiten gestapelt.
  const duel = state.mode === 'x01' && state.sides.length === 2
  // Karten und Cricket-Spalten von links nach rechts in Wurfreihenfolge (nach dem Ausbullen).
  const order = state.side_order?.length === state.sides.length ? state.side_order : state.sides.map((_, i) => i)
  const orderedSides = order.map((i) => state.sides[i])
  const showThrowInput = !!currentParticipant && state.match_active

  // Nach der Aufnahme (3 Darts oder Takeout) auf die Treffer zoomen: Korrigieren geht dort genauer.
  const autoZoom = throwCount === DARTS_PER_VISIT || state.takeout_active
  const zoomed = throwCount > 0 && (zoomOverride ?? autoZoom)

  /** Checkout-Weg einer Seite, für die Seite am Zug mit den restlichen Darts dieser Aufnahme. */
  function checkoutRoute(side: SideState) {
    if (side.remaining == null) return null
    const isOnTurn = side.side_index === state.current_side_index
    const maxDarts = isOnTurn ? Math.max(0, DARTS_PER_VISIT - throwCount) : DARTS_PER_VISIT
    return suggestCheckout(side.remaining, maxDarts, state.x01_out)
  }

  /** Auswahl im DartPicker für den Dart `editingIndex`. */
  async function pickSegment(name: string, multiplier: number) {
    if (editingIndex === null) return
    try {
      await correctThrow(editingIndex, name, multiplier)
      setEditingIndex(null)
      setPickerError(null)
    } catch (e) {
      setPickerError(e instanceof Error ? e.message : 'Korrektur fehlgeschlagen')
    }
  }

  /** Tippen auf die Scheibe: korrigiert den ausgewählten Dart, sonst den ersten leeren Slot. */
  async function pickOnBoard(hit: BoardHit, coords: { x: number; y: number }) {
    const target = selectedDart ?? state.current_throws.findIndex((t) => t === null)
    if (target < 0) {
      setBoardHint('Alle 3 Darts gesetzt – zum Korrigieren erst einen Dart auf der Scheibe antippen.')
      return
    }
    try {
      await correctThrow(target, hit.name, hit.multiplier, coords)
      setSelectedDart(null)
      setBoardHint(null)
    } catch (e) {
      setBoardHint(e instanceof Error ? e.message : 'Korrektur fehlgeschlagen')
    }
  }

  /** Marker auf ein anderes Feld gezogen: wie Antippen des Ziels, nur ohne Umweg über die Auswahl. */
  async function moveDart(index: number, hit: BoardHit, coords: { x: number; y: number }) {
    try {
      await correctThrow(index, hit.name, hit.multiplier, coords)
      setSelectedDart(null)
      setBoardHint(null)
    } catch (e) {
      setBoardHint(e instanceof Error ? e.message : 'Korrektur fehlgeschlagen')
    }
  }

  function selectDart(index: number) {
    setSelectedDart((prev) => (prev === index ? null : index))
    setBoardHint(null)
  }

  async function commit() {
    setCommitting(true)
    setCommitError(null)
    try {
      await commitTakeout()
    } catch (e) {
      setCommitError(e instanceof Error ? e.message : 'Bestätigen fehlgeschlagen')
    } finally {
      setCommitting(false)
    }
  }

  return {
    state,
    throwCount,
    selectedDart,
    boardHint,
    currentSide,
    currentParticipant,
    visitSum,
    duel,
    orderedSides,
    showThrowInput,
    zoomed,
    editingIndex,
    pickerError,
    committing,
    commitError,
    checkoutRoute,
    /** Dart `i` im DartPicker korrigieren (null schließt den Picker). */
    editDart: setEditingIndex,
    pickSegment,
    pickOnBoard,
    moveDart,
    selectDart,
    toggleZoom: () => setZoomOverride(!zoomed),
    commit,
  }
}

export type ScoreboardModel = ReturnType<typeof useScoreboardModel>
