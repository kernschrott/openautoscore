import { useMemo, useState } from 'react'
import type { MatchStats } from '../../types'
import { segmentLabel } from '../../utils/segment'
import { DartBoard } from '../DartBoard'
import { SegmentedControl } from '../SegmentedControl'
import { legLabel, sideColor } from './shared'
import styles from './HeatmapTab.module.css'

const U = 100 // wie in DartBoard: 1 Einheit = 1 % des Scheibenradius

interface Hit {
  x: number
  y: number
  label: string
}

/** Trefferbild auf der Dartscheibe: pro Spieler wählbar, optional auf ein Leg
 * eingegrenzt. Darts ohne Koordinate (manuell gesetzt) fehlen in der Karte,
 * zählen aber in der Trefferliste mit. */
export function HeatmapTab({ stats }: { stats: MatchStats }) {
  const [selected, setSelected] = useState<Set<number>>(() => new Set(stats.players.map((p) => p.player_id)))
  const [legFilter, setLegFilter] = useState('all')

  const legs = legFilter === 'all' ? stats.legs : [stats.legs[Number(legFilter)]].filter(Boolean)

  const perPlayer = useMemo(() => {
    const map = new Map<number, { hits: Hit[]; total: number; labels: Map<string, number> }>()
    for (const p of stats.players) map.set(p.player_id, { hits: [], total: 0, labels: new Map() })
    for (const leg of legs) {
      for (const v of leg.visits) {
        const entry = map.get(v.player_id)
        if (!entry) continue
        for (const t of v.throws) {
          const label = segmentLabel(t.segment.name, t.segment.multiplier)
          entry.total++
          entry.labels.set(label, (entry.labels.get(label) ?? 0) + 1)
          if (t.coords && Math.hypot(t.coords.x, t.coords.y) <= 1.25) {
            entry.hits.push({ x: t.coords.x * U, y: -t.coords.y * U, label })
          }
        }
      }
    }
    return map
  }, [stats, legs])

  function toggle(id: number) {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const legOptions = [
    { value: 'all', label: 'Ganzes Match' },
    ...stats.legs.map((l, i) => ({ value: String(i), label: legLabel(stats, l) })),
  ]

  const overlay = (
    <g>
      <defs>
        {stats.players.map((p) => (
          <radialGradient key={p.player_id} id={`heat-${p.player_id}`}>
            <stop offset="0%" stopColor={sideColor(p.side_index)} stopOpacity="0.75" />
            <stop offset="100%" stopColor={sideColor(p.side_index)} stopOpacity="0" />
          </radialGradient>
        ))}
      </defs>
      {stats.players
        .filter((p) => selected.has(p.player_id))
        .map((p) => (
          <g key={p.player_id}>
            {perPlayer.get(p.player_id)?.hits.map((h, i) => (
              <g key={i} transform={`translate(${h.x} ${h.y})`}>
                <circle r={11} fill={`url(#heat-${p.player_id})`} />
                <circle r={2.2} fill={sideColor(p.side_index)} stroke="#fff" strokeWidth={0.8}>
                  <title>
                    {p.name}: {h.label}
                  </title>
                </circle>
              </g>
            ))}
          </g>
        ))}
    </g>
  )

  const missing = stats.players
    .filter((p) => selected.has(p.player_id))
    .reduce((n, p) => {
      const e = perPlayer.get(p.player_id)
      return n + (e ? e.total - e.hits.length : 0)
    }, 0)

  return (
    <div className={styles.tab}>
      {stats.legs.length > 1 && (
        <SegmentedControl name="Zeitraum" options={legOptions} value={legFilter} onChange={setLegFilter} />
      )}

      <div className={styles.boardWrap}>
        <DartBoard
          throws={[]}
          showDarts={false}
          overlay={overlay}
          className={styles.board}
          ariaLabel="Dartscheibe mit den Treffern der gewählten Spieler. Die Trefferliste steht darunter."
        />
      </div>

      <ul className={styles.players}>
        {stats.players.map((p) => {
          const entry = perPlayer.get(p.player_id)
          const on = selected.has(p.player_id)
          const top = entry ? [...entry.labels.entries()].sort((a, b) => b[1] - a[1]).slice(0, 4) : []
          return (
            <li key={p.player_id}>
              <button
                type="button"
                aria-pressed={on}
                className={`${styles.chip} ${on ? styles.on : ''}`}
                onClick={() => toggle(p.player_id)}
              >
                <span className={styles.dot} style={{ background: sideColor(p.side_index) }} aria-hidden="true" />
                <span className={styles.name}>{p.name}</span>
                <span className={styles.count}>{entry?.total ?? 0} Darts</span>
                <span className={styles.top}>
                  {top.length ? top.map(([label, n]) => `${label} ×${n}`).join(' · ') : 'Keine Darts'}
                </span>
              </button>
            </li>
          )
        })}
      </ul>

      {missing > 0 && <p className={styles.note}>{missing} Darts ohne Koordinate (manuell gesetzt) fehlen in der Karte.</p>}
    </div>
  )
}
