import type { BullOutState, SideState } from '../types'
import { segmentLabel } from '../utils/segment'
import styles from './BullOutPanel.module.css'

/** Ausbullen vor dem ersten Leg: wer gerade wirft, die Treffer der Runde mit
 * Abstand zur Mitte und die schon feststehenden Plätze der Reihenfolge. */
export function BullOutPanel({ bullOut, sides }: { bullOut: BullOutState; sides: SideState[] }) {
  const placed = bullOut.groups.map((g, i) => {
    const from = bullOut.groups.slice(0, i).reduce((n, prev) => n + prev.side_indices.length, 0) + 1
    return { ...g, from, to: from + g.side_indices.length - 1 }
  })

  return (
    <div className={styles.panel}>
      <p className={styles.title}>Ausbullen{bullOut.round > 1 ? ` · Runde ${bullOut.round}` : ''}</p>
      <p className={styles.hint}>Jeder wirft einen Dart aufs Bull, wer näher an der Mitte ist, beginnt.</p>
      {bullOut.notice && <p className={styles.notice}>{bullOut.notice}</p>}

      <ul className={styles.list}>
        {bullOut.throwers.map((t) => (
          <li key={t.side_index} className={`${styles.row} ${t.on_turn ? styles.onTurn : ''}`}>
            <span className={styles.name}>
              {t.player_name}
              {t.player_name !== t.name && <span className={styles.team}> ({t.name})</span>}
            </span>
            <span className={styles.result}>
              {t.throw ? (
                // Der Abstand entscheidet, das Feld steht nur klein darunter. Ohne Koordinaten
                // (z.B. über die Liste korrigiert) zählt nur der Ring.
                <>
                  {t.distance_mm != null ? `${t.distance_mm.toFixed(1)} mm` : 'ohne Abstand'}
                  <span className={styles.field}>{segmentLabel(t.throw.segment.name, t.throw.segment.multiplier)}</span>
                </>
              ) : t.on_turn ? (
                '▶ wirft'
              ) : (
                '–'
              )}
            </span>
          </li>
        ))}
      </ul>

      {placed.length > 1 && (
        <div className={styles.order}>
          <p className={styles.orderTitle}>Reihenfolge</p>
          <ol className={styles.orderList}>
            {placed.map((g) => (
              <li key={g.from} className={g.resolved ? '' : styles.open}>
                <span className={styles.place}>{g.from === g.to ? `${g.from}.` : `${g.from}.–${g.to}.`}</span>
                {g.side_indices.map((i) => sides[i]?.name ?? '?').join(', ')}
                {!g.resolved && <span className={styles.tag}>{g.current ? 'wirft neu' : 'Gleichstand'}</span>}
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  )
}
