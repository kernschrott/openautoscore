import { useState } from 'react'
import type { MatchStats, StatsVisit } from '../../types'
import { segmentLabel } from '../../utils/segment'
import { SegmentedControl } from '../SegmentedControl'
import { ScoreChart } from './ScoreChart'
import { legLabel, sideGradient, sideName, sideVisits } from './shared'
import styles from './BreakdownTab.module.css'

/** Aufschlüsselung: Verlaufsgraph des gewählten Legs und die Aufnahmen als Tabelle. */
export function BreakdownTab({ stats }: { stats: MatchStats }) {
  const [legIndex, setLegIndex] = useState(0)
  const leg = stats.legs[legIndex]
  if (!leg) return <p className={styles.empty}>Keine abgeschlossenen Legs.</p>

  const isX01 = stats.match.mode === 'x01'
  const team = stats.match.team_mode
  const names = new Map(stats.players.map((p) => [p.player_id, p.name]))
  const columns = stats.sides.map((s) => sideVisits(leg, s.side_index))
  const rows = Math.max(...columns.map((c) => c.length))

  // Cricket zeigt den kumulierten Punktestand als "Rest"-Pille.
  const cumulative = columns.map((visits) => {
    let total = 0
    return visits.map((v) => (total += v.points ?? 0))
  })

  const legOptions = stats.legs.map((l, i) => ({ value: String(i), label: legLabel(stats, l) }))

  return (
    <div className={styles.tab}>
      {stats.legs.length > 1 && (
        <SegmentedControl
          name="Leg"
          options={legOptions}
          value={String(legIndex)}
          onChange={(v) => setLegIndex(Number(v))}
        />
      )}

      <h2 className={styles.heading}>{legLabel(stats, leg)} Aufnahmenverlauf</h2>
      <ScoreChart stats={stats} leg={leg} />

      <div className={styles.table} style={{ gridTemplateColumns: `2.5rem repeat(${stats.sides.length}, minmax(0, 1fr))` }}>
        <div />
        {stats.sides.map((s) => (
          <div key={s.side_index} className={styles.head} style={{ background: sideGradient(s.side_index) }}>
            {sideName(stats, s.side_index)}
            {s.side_index === leg.winner_side_index && <span className={styles.winner}>Leg</span>}
          </div>
        ))}
        {Array.from({ length: rows }, (_, r) => (
          <Row
            key={r}
            round={r + 1}
            cells={columns.map((c, i) => ({ visit: c[r], total: cumulative[i][r] }))}
            isX01={isX01}
            team={team}
            names={names}
          />
        ))}
      </div>
    </div>
  )
}

function Row({
  round,
  cells,
  isX01,
  team,
  names,
}: {
  round: number
  cells: { visit: StatsVisit | undefined; total: number | undefined }[]
  isX01: boolean
  team: boolean
  names: Map<number, string>
}) {
  return (
    <>
      <div className={styles.round}>{round}</div>
      {cells.map(({ visit, total }, i) => {
        if (!visit) return <div key={i} className={styles.cellEmpty} />
        const value = isX01 ? (visit.visit_score ?? 0) : (visit.points ?? 0)
        const high = isX01 && value >= 100
        const labels = visit.throws.map((t) => segmentLabel(t.segment.name, t.segment.multiplier))
        return (
          <div key={i} className={`${styles.cell} ${high ? styles.high : ''}`}>
            <div className={styles.main}>
              <span className={styles.value}>{visit.is_bust ? 'BUST' : value}</span>
              {visit.is_checkout && <span className={styles.checkout}>Checkout</span>}
              <span className={styles.throws}>
                {team ? `${names.get(visit.player_id) ?? ''} · ` : ''}
                {labels.join(' ')}
              </span>
            </div>
            <span className={styles.pill}>{isX01 ? visit.score_after : total}</span>
          </div>
        )
      })}
    </>
  )
}
