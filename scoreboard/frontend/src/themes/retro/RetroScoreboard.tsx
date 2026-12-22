import { DartBoard } from '../../components/DartBoard'
import { StandardScoreboard, type ScoreboardProps } from '../../components/Scoreboard'
import { SevenSegment } from '../../components/SevenSegment'
import { BoardHint, DartsRow, InteractiveBoard, ThrowsLabel, VisitControls } from '../../components/scoreboard/parts'
import { useScoreboardModel } from '../../hooks/useScoreboardModel'
import type { SideState } from '../../types'
import s from './RetroScoreboard.module.css'

const RULE = { straight: 'Straight', double: 'Double', master: 'Master' } as const

/** Retro: LED-Anzeigetafel. Links eine Zeile je Spieler (Rest in 7-Segment), rechts Scheibe,
 * Darts und Summe. x01 mit eigenem Layout; Cricket und Ausbullen im Standard-Layout mit Retro-Farben. */
export function RetroScoreboard({ state, lastThrows = null }: ScoreboardProps) {
  const model = useScoreboardModel(state)
  const { orderedSides, currentSide, showThrowInput, visitSum } = model

  if (state.bull_out || state.mode !== 'x01') {
    return (
      <div className={s.root}>
        <StandardScoreboard model={model} lastThrows={lastThrows} />
      </div>
    )
  }

  const showSets = state.sets_to_win > 1
  const bust = !!currentSide?.bust_pending

  function row(side: SideState) {
    const active = side.side_index === state.current_side_index && state.match_active
    const route = model.checkoutRoute(side)
    return (
      <tr key={side.side_index} className={`${s.row} ${active ? s.active : ''}`}>
        <td className={s.turn} aria-label={active ? 'am Zug' : undefined}>
          {active ? '▶' : ''}
        </td>
        <td className={s.nameCell}>
          <span className={s.name}>{side.name}</span>
          {state.team_mode && (
            <span className={s.sub}>
              {side.participants.map((p) => (p.is_on_turn ? `>${p.name}` : p.name)).join(' · ')}
            </span>
          )}
          {state.x01_in !== 'straight' && !side.opened && (
            <span className={s.lamp}>{RULE[state.x01_in]} In offen</span>
          )}
          {side.bust_pending && <span className={`${s.lamp} ${s.lampBust}`}>BUST</span>}
        </td>
        {showSets && (
          <td className={s.small}>
            <SevenSegment value={side.sets_won} digits={1} label={`${side.sets_won} Sets`} />
          </td>
        )}
        <td className={s.small}>
          <SevenSegment value={side.legs_won} digits={1} label={`${side.legs_won} Legs`} />
        </td>
        <td className={`${s.rest} ${side.bust_pending ? s.dim : ''}`}>
          <SevenSegment value={side.remaining} digits={3} label={`Rest ${side.remaining}`} />
        </td>
        <td className={s.avg}>{side.participants.map((p) => p.average.toFixed(1)).join(' / ')}</td>
        <td className={s.route}>{route ? route.map((d) => d.name).join(' ') : ''}</td>
      </tr>
    )
  }

  return (
    <div className={s.root}>
      <div className={s.header}>
        <span>
          LEG <SevenSegment value={state.leg_number} digits={2} className={s.headDigits} />
        </span>
        {showSets && (
          <span>
            SET <SevenSegment value={state.set_number} digits={2} className={s.headDigits} />
          </span>
        )}
        <span className={s.rules}>
          {state.start_score} · {RULE[state.x01_in]} In · {RULE[state.x01_out]} Out
        </span>
      </div>

      <div className={s.layout}>
        <table className={s.table}>
          <thead>
            <tr>
              <th aria-label="am Zug" />
              <th className={s.left}>Spieler</th>
              {showSets && <th>Sets</th>}
              <th>Legs</th>
              <th>Rest</th>
              <th>Ø</th>
              <th className={s.left}>Weg</th>
            </tr>
          </thead>
          <tbody>{orderedSides.map(row)}</tbody>
        </table>

        <div className={s.throwColumn}>
          {showThrowInput ? (
            <>
              <ThrowsLabel model={model} skin={s} />
              <InteractiveBoard model={model} skin={s} />
              <div className={s.visit}>
                <DartsRow model={model} skin={s} showSum={false} />
                <div className={`${s.sum} ${bust ? s.sumBust : ''}`} aria-live="polite">
                  <span className={s.sumLabel}>{bust ? 'Bust' : 'Summe'}</span>
                  <SevenSegment
                    value={bust ? 'bUSt' : visitSum}
                    digits={3}
                    className={s.sumDigits}
                    label={bust ? 'Bust' : `Summe ${visitSum}`}
                  />
                </div>
              </div>
              <BoardHint model={model} skin={s} />
            </>
          ) : (
            <DartBoard throws={lastThrows ?? []} />
          )}
        </div>
      </div>

      <VisitControls model={model} skin={s} />
    </div>
  )
}
