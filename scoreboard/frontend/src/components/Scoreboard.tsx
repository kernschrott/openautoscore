import type { MatchState, SideState, Throw } from '../types'
import { sideGradient } from './matchstats/shared'
import { useScoreboardModel, type ScoreboardModel } from '../hooks/useScoreboardModel'
import { CricketBoard } from './CricketBoard'
import { DartBoard } from './DartBoard'
import { BoardHint, BullOutView, DartsRow, InteractiveBoard, ThrowsLabel, VisitControls } from './scoreboard/parts'
import styles from './Scoreboard.module.css'

export interface ScoreboardProps {
  state: MatchState
  /** Darts der letzten Aufnahme: bleiben nach Matchende als Dartscheibe stehen. */
  lastThrows?: (Throw | null)[] | null
}

/** Standard-Layout des Live-Scoreboards (Karten je Seite). Andere Themes: themes/. */
export function Scoreboard({ state, lastThrows = null }: ScoreboardProps) {
  const model = useScoreboardModel(state)
  return <StandardScoreboard model={model} lastThrows={lastThrows} />
}

/** Bis zu so vielen Legs/Sets als Punkte, darüber als Zahl "2/11". */
const MAX_TALLY_DOTS = 7

/** Gewonnene Legs bzw. Sets mit Beschriftung: ein Punkt je nötigem Gewinn, gewonnene gefüllt. */
function Tally({ label, won, toWin }: { label: string; won: number; toWin: number }) {
  const text = `${label}: ${won} von ${toWin}`
  return (
    <span className={styles.tally} title={text} aria-label={text}>
      <span className={styles.tallyLabel}>{label}</span>
      {toWin <= MAX_TALLY_DOTS ? (
        <span className={styles.tallyDots} aria-hidden="true">
          {Array.from({ length: toWin }, (_, i) => (
            <span key={i} className={`${styles.tallyDot} ${i < won ? styles.tallyDotWon : ''}`} />
          ))}
        </span>
      ) : (
        <b aria-hidden="true">
          {won}/{toWin}
        </b>
      )}
    </span>
  )
}

/** Standard-Ansicht auf ein schon vorhandenes Model: Theme-Layouts fallen für Fälle, die sie nicht
 * selbst gestalten (z.B. Cricket), hierauf zurück, ohne den Zustand (Auswahl, Picker) zu verlieren. */
export function StandardScoreboard({
  model,
  lastThrows = null,
}: {
  model: ScoreboardModel
  lastThrows?: (Throw | null)[] | null
}) {
  const { state, duel, orderedSides, showThrowInput } = model

  function renderCard(side: SideState) {
    const isActive = side.side_index === state.current_side_index
    const cardClass = duel
      ? `${styles.player} ${styles.duelCard} ${isActive ? styles.duelActive : ''}`
      : `${styles.player} ${isActive ? styles.active : ''}`
    const route = model.checkoutRoute(side)
    return (
      <div
        key={side.side_index}
        className={cardClass}
        style={duel && isActive ? { background: 'var(--side-gradient-1)' } : undefined}
      >
        <p className={styles.name}>
          {duel && (
            <span className={styles.identity} style={{ background: sideGradient(side.side_index) }} aria-hidden="true" />
          )}
          {side.name}
        </p>
        {state.team_mode && (
          <p className={styles.teamMembers}>
            {side.participants.map((p) => (p.is_on_turn ? `▶ ${p.name}` : p.name)).join(' · ')}
          </p>
        )}
        {state.mode === 'x01' && state.x01_in !== 'straight' && !side.opened && (
          <p className={styles.openHint}>{state.x01_in === 'master' ? 'Master' : 'Double'} In offen</p>
        )}
        {state.mode === 'x01' ? (
          <div className={styles.scoreRow}>
            <div className={styles.remainingWrap}>
              <p className={`${styles.remaining} ${side.bust_pending ? styles.remainingDimmed : ''}`}>{side.remaining}</p>
              {side.bust_pending && (
                <>
                  <span className={styles.bustStampBig}>BUST</span>
                  <span className={styles.bustStamp}>BUST</span>
                </>
              )}
            </div>
            {route && (
              <div className={styles.checkoutBadges}>
                {route.map((d, i) => (
                  <span key={i} className={styles.checkoutBadge}>
                    {d.name}
                  </span>
                ))}
              </div>
            )}
          </div>
        ) : (
          <p className={`${styles.remaining} ${styles.cricketPoints}`}>{side.points}</p>
        )}
        <div className={styles.meta}>
          {state.sets_to_win > 1 && <Tally label="Sets" won={side.sets_won} toWin={state.sets_to_win} />}
          <Tally label="Legs" won={side.legs_won} toWin={state.legs_to_win} />
          {state.mode === 'x01' ? (
            duel ? (
              <span>
                Leg {side.participants.map((p) => p.leg_average.toFixed(1)).join(' / ')} · Match{' '}
                {side.participants.map((p) => p.average.toFixed(1)).join(' / ')}
              </span>
            ) : (
              <span>Ø {side.participants.map((p) => p.average.toFixed(1)).join(' / ')}</span>
            )
          ) : (
            <span>MPR {side.participants.map((p) => p.mpr.toFixed(2)).join(' / ')}</span>
          )}
        </div>
      </div>
    )
  }

  if (state.bull_out) return <BullOutView model={model} />

  return (
    <div>
      <p className={styles.legLabel}>
        Leg {state.leg_number}
        {state.sets_to_win > 1 ? ` · Set ${state.set_number}` : ''}
      </p>

      {duel ? (
        <>
          {showThrowInput && (
            <div className={styles.throwBar}>
              <ThrowsLabel model={model} />
              <DartsRow model={model} />
            </div>
          )}
          <div className={styles.duel}>
            {renderCard(orderedSides[0])}
            <div className={styles.duelBoard}>
              {showThrowInput ? <InteractiveBoard model={model} /> : <DartBoard throws={lastThrows ?? []} />}
            </div>
            {renderCard(orderedSides[1])}
          </div>
          <BoardHint model={model} />
        </>
      ) : (
        <>
          <div className={styles.board} style={{ gridTemplateColumns: `repeat(${state.sides.length}, 1fr)` }}>
            {orderedSides.map(renderCard)}
          </div>

          {state.mode === 'cricket' && (
            <CricketBoard
              sides={orderedSides}
              targets={state.cricket_targets}
              currentSideIndex={state.current_side_index}
            />
          )}

          {showThrowInput && (
            <div className={styles.throws}>
              <ThrowsLabel model={model} />
              <div className={styles.throwsLayout}>
                <InteractiveBoard model={model} />
                <DartsRow model={model} />
              </div>
              <BoardHint model={model} />
            </div>
          )}

          {!state.match_active && lastThrows && (
            <div className={styles.throws}>
              <div className={styles.throwsLayout}>
                <DartBoard throws={lastThrows} />
              </div>
            </div>
          )}
        </>
      )}

      <VisitControls model={model} />
    </div>
  )
}
