import type { CSSProperties } from 'react'
import type { Throw } from '../types'
import styles from './DartToast.module.css'

function label(segment: Throw['segment']): string {
  if (segment.multiplier === 0) return 'MISS'
  if (segment.name === 'SB') return 'BULL'
  if (segment.name === 'DB') return 'BULLS-EYE'
  return segment.name
}

/** Kurzer Detection-Check im Menü: fällt im Bust-Stil in den Screen, sobald
 * das Board einen Dart auswertet. Der Aufrufer blendet ihn nach ~1 s aus. */
export function DartToast({ segment }: { segment: Throw['segment'] }) {
  const text = label(segment)
  // Anzahl Zeichen steuert die Schriftgröße (siehe .stamp), damit lange Texte ins Bild passen.
  return (
    <div className={styles.toast} role="status">
      <span className={styles.stamp} style={{ '--chars': text.length } as CSSProperties}>
        {text}
      </span>
    </div>
  )
}
