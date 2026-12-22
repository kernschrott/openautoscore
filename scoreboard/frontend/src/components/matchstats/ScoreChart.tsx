import { useState } from 'react'
import type { MatchStats, StatsLeg } from '../../types'
import { sideColor, sideName, sideVisits } from './shared'
import styles from './ScoreChart.module.css'

const W = 600
const H = 240
const PAD = { left: 40, right: 16, top: 14, bottom: 28 }

interface Series {
  side: number
  /** Index = Runde (0 = Start). */
  values: number[]
}

/** Liniengraph des Leg-Verlaufs: x01 = Restscore je Aufnahme (fällt auf 0),
 * Cricket = kumulierte Punkte. Eine Linie je Seite, Hover zeigt alle Werte der Runde. */
export function ScoreChart({ stats, leg }: { stats: MatchStats; leg: StatsLeg }) {
  const [hover, setHover] = useState<number | null>(null)
  const isX01 = stats.match.mode === 'x01'
  const start = stats.match.x01_start_score

  const series: Series[] = stats.sides.map((s) => {
    const visits = sideVisits(leg, s.side_index)
    if (isX01) {
      return { side: s.side_index, values: [start, ...visits.map((v) => v.score_after ?? 0)] }
    }
    let total = 0
    return { side: s.side_index, values: [0, ...visits.map((v) => (total += v.points ?? 0))] }
  })

  const rounds = Math.max(1, ...series.map((s) => s.values.length - 1))
  const yMax = isX01 ? start : Math.max(10, ...series.flatMap((s) => s.values))
  const yStep = niceStep(yMax)
  const yTicks: number[] = []
  for (let v = 0; v <= yMax; v += yStep) yTicks.push(v)
  const xStep = Math.max(1, Math.ceil(rounds / 12))
  const xTicks: number[] = []
  for (let r = xStep; r <= rounds; r += xStep) xTicks.push(r)

  const x = (r: number) => PAD.left + (r / rounds) * (W - PAD.left - PAD.right)
  const y = (v: number) => PAD.top + (1 - v / yMax) * (H - PAD.top - PAD.bottom)
  const path = (s: Series) => s.values.map((v, r) => `${r === 0 ? 'M' : 'L'}${x(r).toFixed(1)} ${y(v).toFixed(1)}`).join(' ')

  const hoverX = hover === null ? 0 : x(hover)

  return (
    <div className={styles.wrap}>
      <ul className={styles.legend}>
        {series.map((s) => (
          <li key={s.side}>
            <span className={styles.swatch} style={{ background: sideColor(s.side) }} aria-hidden="true" />
            {sideName(stats, s.side)}
          </li>
        ))}
      </ul>
      <svg
        className={styles.chart}
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`${isX01 ? 'Restscore' : 'Punkte'} je Aufnahme. Alle Werte stehen in der Tabelle darunter.`}
        onMouseLeave={() => setHover(null)}
      >
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} className={styles.grid} />
            <text x={PAD.left - 6} y={y(v)} className={styles.tickY}>
              {v}
            </text>
          </g>
        ))}
        {xTicks.map((r) => (
          <text key={r} x={x(r)} y={H - 8} className={styles.tickX}>
            {r}
          </text>
        ))}

        {hover !== null && <line x1={hoverX} x2={hoverX} y1={PAD.top} y2={H - PAD.bottom} className={styles.crosshair} />}

        {series.map((s) => (
          <g key={s.side} style={{ color: sideColor(s.side) }}>
            <path d={path(s)} className={styles.line} />
            {(hover === null ? [s.values.length - 1] : [Math.min(hover, s.values.length - 1)]).map((r) => (
              <circle key={r} cx={x(r)} cy={y(s.values[r])} r={4.5} className={styles.dot} />
            ))}
          </g>
        ))}

        {/* Trefferflächen: je Runde eine Spalte, größer als die Marker. */}
        {Array.from({ length: rounds + 1 }, (_, r) => (
          <rect
            key={r}
            x={x(r) - (W - PAD.left - PAD.right) / rounds / 2}
            y={PAD.top}
            width={(W - PAD.left - PAD.right) / rounds}
            height={H - PAD.top - PAD.bottom}
            className={styles.hit}
            onMouseEnter={() => setHover(r)}
            onClick={() => setHover(r)}
          />
        ))}
      </svg>
      {hover !== null && (
        <div
          className={styles.tooltip}
          style={{ left: `${(hoverX / W) * 100}%`, transform: hoverX / W > 0.6 ? 'translateX(-105%)' : 'translateX(5%)' }}
        >
          <strong>{hover === 0 ? 'Start' : `Aufnahme ${hover}`}</strong>
          {series.map((s) => (
            <div key={s.side} className={styles.tipRow}>
              <span className={styles.swatch} style={{ background: sideColor(s.side) }} aria-hidden="true" />
              {sideName(stats, s.side)}: {s.values[Math.min(hover, s.values.length - 1)]}
              {isX01 ? '' : ' Punkte'}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function niceStep(max: number): number {
  if (max >= 300) return 100
  if (max >= 100) return 50
  if (max >= 50) return 25
  return 10
}
