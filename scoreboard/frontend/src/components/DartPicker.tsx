import { useState } from 'react'
import styles from './DartPicker.module.css'

const MULTIPLIERS: { label: string; value: 1 | 2 | 3; prefix: 'S' | 'D' | 'T' }[] = [
  { label: 'Single', value: 1, prefix: 'S' },
  { label: 'Double', value: 2, prefix: 'D' },
  { label: 'Triple', value: 3, prefix: 'T' },
]

export function DartPicker({
  onSelect,
  onCancel,
  error,
}: {
  onSelect: (name: string, multiplier: number) => void
  onCancel: () => void
  error?: string | null
}) {
  const [multiplier, setMultiplier] = useState<1 | 2 | 3>(1)
  const prefix = MULTIPLIERS.find((m) => m.value === multiplier)!.prefix

  return (
    <div className={styles.overlay} onClick={onCancel}>
      <div className={styles.panel} onClick={(e) => e.stopPropagation()}>
        <p className={styles.title}>Wurf korrigieren</p>
        {error && <p className={styles.error}>{error}</p>}
        <div className={styles.multipliers}>
          {MULTIPLIERS.map((m) => (
            <button
              key={m.value}
              className={`${styles.multiplierBtn} ${multiplier === m.value ? styles.active : ''}`}
              onClick={() => setMultiplier(m.value)}
            >
              {m.label}
            </button>
          ))}
        </div>
        <div className={styles.grid}>
          {Array.from({ length: 20 }, (_, i) => i + 1).map((n) => (
            <button key={n} className={styles.numBtn} onClick={() => onSelect(`${prefix}${n}`, multiplier)}>
              {n}
            </button>
          ))}
        </div>
        <div className={styles.extras}>
          <button className={styles.extraBtn} onClick={() => onSelect('SB', 1)}>
            Bull (25)
          </button>
          <button className={styles.extraBtn} onClick={() => onSelect('DB', 2)}>
            Bulls-eye (50)
          </button>
          <button className={styles.extraBtn} onClick={() => onSelect('0', 0)}>
            Fehlwurf
          </button>
        </div>
        <button className={styles.cancelBtn} onClick={onCancel}>
          Abbrechen
        </button>
      </div>
    </div>
  )
}
