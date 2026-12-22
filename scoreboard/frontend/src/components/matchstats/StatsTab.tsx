import type { MatchStats, StatsPlayer } from '../../types'
import { sideGradient } from './shared'
import styles from './StatsTab.module.css'

interface Metric {
  label: string
  value: (p: StatsPlayer) => number
  format?: (n: number) => string
  /** Welcher Wert gewinnt die Zeile? */
  better: 'high' | 'low' | null
}

const dash = (n: number) => (n > 0 ? String(n) : '–')

const X01_METRICS: Metric[] = [
  { label: 'Ø 3 Darts', value: (p) => p.three_dart_avg, format: (n) => n.toFixed(1), better: 'high' },
  { label: 'Ø First 9', value: (p) => p.first9_avg, format: (n) => n.toFixed(1), better: 'high' },
  { label: 'Legs gewonnen', value: (p) => p.legs_won, better: 'high' },
  { label: '180er', value: (p) => p.count_180, better: 'high' },
  { label: '140+', value: (p) => p.count_140, better: 'high' },
  { label: '100+', value: (p) => p.count_100, better: 'high' },
  { label: 'Höchstes Finish', value: (p) => p.best_finish, format: dash, better: 'high' },
  { label: 'Bestes Leg (Darts)', value: (p) => p.best_leg_darts, format: dash, better: 'low' },
  { label: 'Busts', value: (p) => p.busts, better: 'low' },
  { label: 'Darts', value: (p) => p.darts, better: null },
]

const CRICKET_METRICS: Metric[] = [
  { label: 'Marks pro Runde', value: (p) => p.marks_per_round, format: (n) => n.toFixed(2), better: 'high' },
  { label: 'Legs gewonnen', value: (p) => p.legs_won, better: 'high' },
  { label: 'Marks', value: (p) => p.marks, better: 'high' },
  { label: 'Punkte', value: (p) => p.cricket_points, better: null },
  { label: 'Bestes Leg (Darts)', value: (p) => p.best_leg_darts, format: dash, better: 'low' },
  { label: 'Darts', value: (p) => p.darts, better: null },
]

/** Kennzahlen aller Spieler nebeneinander; der bessere Wert je Zeile ist hervorgehoben. */
export function StatsTab({ stats }: { stats: MatchStats }) {
  const metrics = stats.match.mode === 'x01' ? X01_METRICS : CRICKET_METRICS
  const players = stats.players

  return (
    <div className={styles.table} style={{ gridTemplateColumns: `minmax(8rem, 1.4fr) repeat(${players.length}, minmax(0, 1fr))` }}>
      <div />
      {players.map((p) => (
        <div key={p.player_id} className={styles.head} style={{ background: sideGradient(p.side_index) }}>
          {p.name}
        </div>
      ))}
      {metrics.map((m) => {
        const values = players.map(m.value)
        const nonZero = values.filter((v) => v > 0)
        const best =
          m.better === 'high'
            ? Math.max(...values)
            : m.better === 'low' && nonZero.length
              ? Math.min(...nonZero)
              : null
        return (
          <MetricRow key={m.label} label={m.label}>
            {values.map((v, i) => {
              const leads = best !== null && v === best && v > 0 && new Set(values).size > 1
              return (
                <div key={players[i].player_id} className={`${styles.cell} ${leads ? styles.lead : ''}`}>
                  {m.format ? m.format(v) : v}
                </div>
              )
            })}
          </MetricRow>
        )
      })}
    </div>
  )
}

function MetricRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <div className={styles.label}>{label}</div>
      {children}
    </>
  )
}
