import type { CSSProperties } from 'react'
import { DartBoard } from '../../components/DartBoard'
import { StandardScoreboard, type ScoreboardProps } from '../../components/Scoreboard'
import { BoardHint, DartsRow, InteractiveBoard, VisitControls } from '../../components/scoreboard/parts'
import { useScoreboardModel, type ScoreboardModel } from '../../hooks/useScoreboardModel'
import type { SideState } from '../../types'
import s from './CyberScoreboard.module.css'

const RULE = { straight: 'Straight', double: 'Double', master: 'Master' } as const
const pad2 = (n: number) => String(n).padStart(2, '0')

/** Neon-Farbe einer Seite (fest je Seite, nicht je Position, wie die Farben der Statistik). */
const neon = (side: SideState) => ({ '--neon': `var(--neon-${(side.side_index % 4) + 1})` }) as CSSProperties

/** Cyberpunk: HUD-Kopf, Panels mit abgeschrägten Ecken und Neon-Rahmen je Spieler, Glitch bei BUST.
 * Duell: Panel | Scheibe | Panel. x01 mit eigenem Layout; Cricket und Ausbullen im Standard-Layout
 * mit Cyberpunk-Farben. */
export function CyberScoreboard({ state, lastThrows = null }: ScoreboardProps) {
  const model = useScoreboardModel(state)
  const { orderedSides, duel, showThrowInput, currentSide, currentParticipant } = model

  if (state.bull_out || state.mode !== 'x01') {
    return (
      <div className={s.root}>
        <StandardScoreboard model={model} lastThrows={lastThrows} />
      </div>
    )
  }

  const onTurn =
    showThrowInput && currentSide
      ? `${currentSide.name}${state.team_mode && currentParticipant ? ` / ${currentParticipant.name}` : ''}`
      : null

  const board = showThrowInput ? <InteractiveBoard model={model} skin={s} /> : <DartBoard throws={lastThrows ?? []} />

  return (
    <div className={s.root}>
      <div className={s.hud}>
        <span className={s.hudKey}>//</span>
        <span>
          LEG <b>{pad2(state.leg_number)}</b>
        </span>
        {state.sets_to_win > 1 && (
          <span>
            SET <b>{pad2(state.set_number)}</b>
          </span>
        )}
        <span className={s.hudRules}>
          {state.start_score} · {RULE[state.x01_in]} in · {RULE[state.x01_out]} out
        </span>
        {onTurn && (
          <span className={s.hudTurn}>
            <span className={s.pulse} aria-hidden="true" /> {onTurn}
          </span>
        )}
      </div>

      {duel ? (
        <div className={s.duel}>
          <Panel model={model} side={orderedSides[0]} position={0} big />
          <div className={s.center}>
            {board}
            {showThrowInput && <Visit model={model} />}
          </div>
          <Panel model={model} side={orderedSides[1]} position={1} big />
        </div>
      ) : (
        <>
          <div className={s.grid} style={{ gridTemplateColumns: `repeat(${orderedSides.length}, minmax(0, 1fr))` }}>
            {orderedSides.map((side, i) => (
              <Panel key={side.side_index} model={model} side={side} position={i} />
            ))}
          </div>
          <div className={s.deck}>
            {board}
            {showThrowInput && <Visit model={model} />}
          </div>
        </>
      )}

      <BoardHint model={model} skin={s} />
      <VisitControls model={model} skin={s} />
    </div>
  )
}

function Panel({
  model,
  side,
  position,
  big = false,
}: {
  model: ScoreboardModel
  side: SideState
  position: number
  big?: boolean
}) {
  const { state } = model
  const active = side.side_index === state.current_side_index && state.match_active
  const route = model.checkoutRoute(side)
  return (
    <div className={`${s.panelWrap} ${active ? s.panelActive : ''}`} style={neon(side)}>
      <section className={s.panel}>
        <div className={s.panelInner}>
          <header className={s.panelHead}>
            <span className={s.tag}>P{position + 1}</span>
            <span className={s.name}>{side.name}</span>
            {active && <span className={s.live}>LIVE</span>}
          </header>
          {state.team_mode && (
            <p className={s.sub}>{side.participants.map((p) => (p.is_on_turn ? `▸ ${p.name}` : p.name)).join(' · ')}</p>
          )}
          {state.x01_in !== 'straight' && !side.opened && (
            <p className={s.sub}>{RULE[state.x01_in]} in offen</p>
          )}
          <div className={s.scoreLine}>
            <span
              className={`${s.remaining} ${big ? s.remainingBig : ''} ${side.bust_pending ? s.glitch : ''}`}
              data-text={side.remaining ?? ''}
            >
              {side.remaining}
            </span>
            {side.bust_pending && <span className={s.bust}>BUST</span>}
          </div>
          <div className={s.routeLine}>
            {route?.map((d, i) => (
              <span key={i} className={s.chip}>
                {d.name}
              </span>
            ))}
          </div>
          <footer className={s.stats}>
            <span>
              LEGS <b>{side.legs_won}</b>
            </span>
            {state.sets_to_win > 1 && (
              <span>
                SETS <b>{side.sets_won}</b>
              </span>
            )}
            <span>
              Ø <b>{side.participants.map((p) => p.average.toFixed(1)).join(' / ')}</b>
            </span>
            <span>
              LEG Ø <b>{side.participants.map((p) => p.leg_average.toFixed(1)).join(' / ')}</b>
            </span>
          </footer>
        </div>
      </section>
    </div>
  )
}

/** Darts der Aufnahme und Summe (Neon-Gelb, bei Bust rot mit Glitch). */
function Visit({ model }: { model: ScoreboardModel }) {
  const bust = !!model.currentSide?.bust_pending
  return (
    <div className={s.visit}>
      <DartsRow model={model} skin={s} showSum={false} />
      <div className={`${s.sum} ${bust ? s.sumBust : ''}`} aria-live="polite">
        <span className={s.sumLabel}>{bust ? 'BUST' : 'SUMME'}</span>
        <span className={`${s.sumValue} ${bust ? s.glitch : ''}`} data-text={bust ? 0 : model.visitSum}>
          {bust ? 0 : model.visitSum}
        </span>
      </div>
    </div>
  )
}
