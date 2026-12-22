import { useEffect, useRef, useState } from 'react'
import { abortMatch, commitTakeout, createMatch, resetBoard, startMatch, undoVisit } from '../api/client'
import { AchievementBanner } from '../components/AchievementBanner'
import { DartToast } from '../components/DartToast'
import { LogOverlay } from '../components/LogOverlay'
import { MatchSetup } from '../components/MatchSetup'
import { MatchStats } from '../components/matchstats/MatchStats'
import { StartMenu } from '../components/StartMenu'
import { WinnerCelebration } from '../components/WinnerCelebration'
import { useLiveMatch } from '../hooks/useLiveMatch'
import { useSettings } from '../hooks/useSettings'
import { ThemedScoreboard } from '../themes/ThemedScoreboard'
import styles from './LivePage.module.css'

type Phase = 'menu' | 'setup' | 'match' | 'ended' | 'stats'

export function LivePage({
  onNavigatePlayers,
  onNavigateTournaments,
  onNavigateSettings,
  onNavigateCalibration,
}: {
  onNavigatePlayers: () => void
  onNavigateTournaments: () => void
  onNavigateSettings: () => void
  onNavigateCalibration: () => void
}) {
  const { state, log, winner, achievement: detected, lastThrows, lastDart, lastMatchId } = useLiveMatch()
  const { achievementsEnabled } = useSettings()
  const achievement = achievementsEnabled ? detected : null
  const [phase, setPhase] = useState<Phase>('menu')
  const [aborting, setAborting] = useState(false)
  const [abortError, setAbortError] = useState<string | null>(null)
  const [rematching, setRematching] = useState(false)
  const [rematchError, setRematchError] = useState<string | null>(null)
  const [finishing, setFinishing] = useState(false)
  // Siegerscreen ausgeblendet, um den letzten Wurf zu korrigieren (#42). Gilt nur für diesen Sieg:
  // ändert die Korrektur den Sieger oder fällt der Sieg weg, kommt der Screen von selbst neu.
  const [correctingFor, setCorrectingFor] = useState<string | null>(null)
  const [logOpen, setLogOpen] = useState(false)
  const [resetting, setResetting] = useState(false)
  const [resetError, setResetError] = useState<string | null>(null)
  const [undoing, setUndoing] = useState(false)
  const [undoError, setUndoError] = useState<string | null>(null)
  const wasActiveRef = useRef(false)
  const abortedRef = useRef(false)
  const matchActive = state?.match_active ?? false

  useEffect(() => {
    if (matchActive) {
      setPhase('match')
    } else if (wasActiveRef.current) {
      // Abbruch geht direkt ins Menue, nur ein echtes Matchende zeigt die Gewinner-Szene.
      // Hat ein Button (Statistik/Beenden) den Commit schon ausgeloest, bleibt dessen Phase stehen.
      const aborted = abortedRef.current
      abortedRef.current = false
      setPhase((p) => (aborted ? 'menu' : p === 'stats' || p === 'menu' ? p : 'ended'))
    }
    wasActiveRef.current = matchActive
  }, [matchActive])

  async function handleAbort() {
    if (!state?.match_id) return
    if (!confirm('Match wirklich abbrechen?')) return
    setAborting(true)
    setAbortError(null)
    abortedRef.current = true
    try {
      await abortMatch(state.match_id)
    } catch (e) {
      abortedRef.current = false
      setAbortError(e instanceof Error ? e.message : 'Abbrechen fehlgeschlagen')
    } finally {
      setAborting(false)
    }
  }

  /** Ein Klick auf Rematch/Statistik/Beenden gilt wie ein Takeout: die laufende Aufnahme (der Sieg)
   * wird committet, dann folgt die Aktion. Ohne Klick bleibt das Korrekturfenster offen. */
  async function commitThen(action: () => void | Promise<void>) {
    setFinishing(true)
    setRematchError(null)
    try {
      if (state?.match_active) {
        try {
          await commitTakeout()
        } catch (e) {
          // 409: das Board hat in der Zwischenzeit selbst committet.
          if (!(e instanceof Error && e.message.includes('Kein laufendes Match'))) throw e
        }
      }
      await action()
    } catch (e) {
      setRematchError(e instanceof Error ? e.message : 'Bestätigen fehlgeschlagen')
    } finally {
      setFinishing(false)
    }
  }

  async function handleResetBoard() {
    setResetting(true)
    setResetError(null)
    try {
      await resetBoard()
    } catch (e) {
      setResetError(e instanceof Error ? e.message : 'Reset fehlgeschlagen')
    } finally {
      setResetting(false)
    }
  }

  async function handleUndo() {
    setUndoing(true)
    setUndoError(null)
    try {
      await undoVisit()
    } catch (e) {
      setUndoError(e instanceof Error ? e.message : 'Zurücknehmen fehlgeschlagen')
    } finally {
      setUndoing(false)
    }
  }

  const canRematch =
    !!state && !state.tournament_match && state.sides.every((s) => s.participants.every((p) => p.player_id != null))

  async function handleRematch() {
    if (!state || !canRematch) return
    setRematching(true)
    setRematchError(null)
    try {
      // Rematch ohne Ausbullen: der letzte Sieger beginnt, die übrigen folgen in der bisherigen Reihenfolge.
      const order = state.side_order?.length === state.sides.length ? state.side_order : state.sides.map((_, i) => i)
      const start = winner ? Math.max(0, order.indexOf(winner.sideIndex)) : 0
      const sides = [...order.slice(start), ...order.slice(0, start)].map((i) => ({
        player_ids: state.sides[i].participants.map((p) => p.player_id as number),
      }))
      const match = await createMatch({
        mode: state.mode,
        sides,
        x01_start_score: state.mode === 'x01' ? state.start_score : undefined,
        x01_in: state.mode === 'x01' ? state.x01_in : undefined,
        x01_out: state.mode === 'x01' ? state.x01_out : undefined,
        legs_to_win: state.legs_to_win,
        sets_to_win: state.sets_to_win,
        cricket_cutthroat: state.mode === 'cricket' ? state.cricket_cutthroat : undefined,
        bull_out: false,
      })
      await startMatch(match.id)
    } catch (e) {
      setRematchError(e instanceof Error ? e.message : 'Rematch fehlgeschlagen')
    } finally {
      setRematching(false)
    }
  }

  if (!state) {
    return (
      <div className={styles.page}>
        <p className={styles.empty}>Lade Spielstand ...</p>
      </div>
    )
  }

  if (phase === 'menu') {
    return (
      <>
        <StartMenu
          onNewGame={() => setPhase('setup')}
          onPlayers={onNavigatePlayers}
          onTournaments={onNavigateTournaments}
          onSettings={onNavigateSettings}
          onCalibration={onNavigateCalibration}
        />
        {lastDart && <DartToast key={lastDart.id} segment={lastDart.segment} />}
      </>
    )
  }

  if (phase === 'setup') {
    return (
      <>
        <MatchSetup onBack={() => setPhase('menu')} />
        {lastDart && <DartToast key={lastDart.id} segment={lastDart.segment} />}
      </>
    )
  }

  // Die ID aus dem provisorischen Sieg ist schon vor `match_completed` bekannt.
  const statsMatchId = winner?.matchId ?? lastMatchId

  if (phase === 'stats' && statsMatchId != null) {
    return <MatchStats matchId={statsMatchId} onBack={() => setPhase('ended')} />
  }

  // Die Buttons stehen schon beim erkannten Sieg da, nicht erst nach Takeout und Reset.
  const showEndRow = phase === 'ended' || (phase === 'match' && !!winner)
  const endBusy = rematching || finishing
  const winnerKey = winner ? `${winner.matchId}-${winner.sideIndex}` : null
  // Korrigieren geht nur, solange der Sieg noch nicht gewertet ist (Match läuft noch).
  const correcting = winnerKey !== null && correctingFor === winnerKey && state.match_active
  const showWinnerScreen = !!winner && !correcting

  const endButtons = (
    <>
      {state.tournament_match ? (
        <>
          {statsMatchId != null && (
            <button className={styles.backToMenuBtn} onClick={() => commitThen(() => setPhase('stats'))} disabled={endBusy}>
              Statistik
            </button>
          )}
          <button className={styles.rematchBtn} onClick={() => commitThen(onNavigateTournaments)} disabled={endBusy}>
            Zurück zum Turnier
          </button>
        </>
      ) : (
        <>
          {canRematch && (
            <button className={styles.rematchBtn} onClick={() => commitThen(handleRematch)} disabled={endBusy}>
              {rematching ? 'Starte …' : 'Rematch'}
            </button>
          )}
          {statsMatchId != null && (
            <button className={styles.backToMenuBtn} onClick={() => commitThen(() => setPhase('stats'))} disabled={endBusy}>
              Statistik
            </button>
          )}
          <button className={styles.backToMenuBtn} onClick={() => commitThen(() => setPhase('menu'))} disabled={endBusy}>
            Beenden
          </button>
        </>
      )}
    </>
  )

  return (
    <div className={styles.page}>
      <div className={styles.toolbar}>
        {log.length > 0 && (
          <button
            className={styles.iconBtn}
            onClick={() => setLogOpen((o) => !o)}
            aria-expanded={logOpen}
            aria-label={logOpen ? 'Log ausblenden' : 'Log anzeigen'}
            title={logOpen ? 'Log ausblenden' : `Log anzeigen (${log.length})`}
          >
            ☰ <span className={styles.badge}>{log.length}</span>
          </button>
        )}
        {phase === 'match' && (
          <button
            className={styles.iconBtn}
            onClick={handleUndo}
            disabled={undoing || !state.can_undo}
            aria-label="Letzte Aufnahme zurücknehmen"
            title={
              undoError ??
              (state.can_undo
                ? `Aufnahme von ${state.undo_player} zurücknehmen und korrigieren`
                : state.undo_active
                  ? 'Zurückgenommene Aufnahme erst bestätigen'
                  : 'Zurücknehmen geht nur im laufenden Leg und erst, wenn die Darts gezogen sind')
            }
          >
            {undoing ? '…' : undoError ? '⚠' : '↶'}
          </button>
        )}
        <button
          className={styles.iconBtn}
          onClick={handleResetBoard}
          disabled={resetting}
          aria-label="Board zurücksetzen"
          title={resetError ?? 'Board zurücksetzen (Takeout hängt)'}
        >
          {resetting ? '…' : resetError ? '⚠' : '↻'}
        </button>
        {phase === 'match' && (
          <button
            className={`${styles.iconBtn} ${styles.danger}`}
            onClick={handleAbort}
            disabled={aborting}
            aria-label="Spiel abbrechen"
            title={aborting ? 'Breche ab …' : 'Spiel abbrechen'}
          >
            ✕
          </button>
        )}
      </div>
      {abortError && <p className={styles.abortError}>{abortError}</p>}

      <div className={styles.scoreboardWrap}>
        {/* Layout des gewählten Themes (Retro, Cyberpunk ...), sonst das Standard-Scoreboard */}
        <ThemedScoreboard state={state} lastThrows={phase === 'ended' ? lastThrows : null} />
        {achievement && !winner && <AchievementBanner achievement={achievement} id={achievement.id} />}
      </div>

      {/* Siegerscreen (#42): ganzer Bildschirm abgedunkelt, ruhige Karte mit Sieger und Endknöpfen.
          "Letzten Wurf korrigieren" blendet ihn aus, bis die Korrektur fertig ist. */}
      {showWinnerScreen && (
        <div className={styles.winnerScreen} role="dialog" aria-modal="true" aria-label={`${winner.name} gewinnt`}>
          <div className={styles.winnerCard}>
            <WinnerCelebration name={winner.name} achievement={achievement?.checkout ? achievement : null} />
            <div className={styles.endedRow}>{endButtons}</div>
            {rematchError && <p className={styles.abortError}>{rematchError}</p>}
            {state.match_active && (
              <button className={styles.correctBtn} onClick={() => setCorrectingFor(winnerKey)} disabled={endBusy}>
                Letzten Wurf korrigieren
              </button>
            )}
          </div>
        </div>
      )}

      {correcting && (
        <div className={styles.correctBar} role="status">
          <span>Letzten Wurf korrigieren: Dart antippen oder ziehen.</span>
          <button className={styles.rematchBtn} onClick={() => setCorrectingFor(null)}>
            Fertig
          </button>
        </div>
      )}

      {/* Ohne Sieger (sollte nicht vorkommen) bleiben die Endknöpfe unter dem Spielstand. */}
      {showEndRow && !winner && (
        <div className={styles.endedRow}>
          {endButtons}
          {rematchError && <p className={styles.abortError}>{rematchError}</p>}
        </div>
      )}

      {logOpen && <LogOverlay entries={log} onClose={() => setLogOpen(false)} />}
    </div>
  )
}
