import type { X01Rule } from '../types'
import { SegmentedControl } from './SegmentedControl'
import styles from './X01RuleSelect.module.css'

const RULE_OPTIONS: { value: X01Rule; label: string }[] = [
  { value: 'straight', label: 'Straight' },
  { value: 'double', label: 'Double' },
  { value: 'master', label: 'Master' },
]

/** Check-in/Check-out-Auswahl für x01 - gemeinsam für Einzelspiel und Turnier. */
export function X01RuleSelect({
  x01In,
  x01Out,
  onChangeIn,
  onChangeOut,
}: {
  x01In: X01Rule
  x01Out: X01Rule
  onChangeIn: (rule: X01Rule) => void
  onChangeOut: (rule: X01Rule) => void
}) {
  return (
    <>
      <p className={styles.label}>Check-in</p>
      <SegmentedControl name="Check-in" options={RULE_OPTIONS} value={x01In} onChange={onChangeIn} />
      <p className={styles.label}>Check-out</p>
      <SegmentedControl name="Check-out" options={RULE_OPTIONS} value={x01Out} onChange={onChangeOut} />
      <p className={styles.hint}>Master = Double oder Triple</p>
    </>
  )
}
