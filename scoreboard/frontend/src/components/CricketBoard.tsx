import type { CricketTarget, SideState } from '../types'
import styles from './CricketBoard.module.css'

const TARGET_LABEL: Record<CricketTarget, string> = {
  '20': '20',
  '19': '19',
  '18': '18',
  '17': '17',
  '16': '16',
  '15': '15',
  B: 'Bull',
}

function marksGlyph(count: number): string {
  if (count <= 0) return ''
  if (count === 1) return '/'
  if (count === 2) return '✕'
  return '⊘'
}

export function CricketBoard({
  sides,
  targets,
  currentSideIndex,
}: {
  sides: SideState[]
  targets: CricketTarget[]
  currentSideIndex: number
}) {
  return (
    <div className={styles.wrap}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th className={styles.cornerCell} />
            {sides.map((s) => (
              <th key={s.side_index} className={`${styles.sideHead} ${s.side_index === currentSideIndex ? styles.activeCol : ''}`}>
                {s.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {targets.map((t) => (
            // "Dead" row: every side has closed it, so it can't score any more.
            <tr key={t} className={sides.every((s) => (s.marks?.[t] ?? 0) >= 3) ? styles.deadRow : ''}>
              <td className={styles.targetLabel}>{TARGET_LABEL[t]}</td>
              {sides.map((s) => {
                const marks = s.marks?.[t] ?? 0
                return (
                  <td
                    key={s.side_index}
                    className={`${styles.markCell} ${s.side_index === currentSideIndex ? styles.activeCol : ''} ${marks >= 3 ? styles.closed : ''}`}
                  >
                    {marksGlyph(marks)}
                  </td>
                )
              })}
            </tr>
          ))}
          <tr>
            <td className={styles.targetLabel}>Punkte</td>
            {sides.map((s) => (
              <td key={s.side_index} className={`${styles.pointsCell} ${s.side_index === currentSideIndex ? styles.activeCol : ''}`}>
                {s.points ?? 0}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </div>
  )
}
