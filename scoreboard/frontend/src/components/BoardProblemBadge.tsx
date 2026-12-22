import { useCalibStatus } from '../hooks/useCalibStatus'
import styles from './BoardProblemBadge.module.css'

/** Hinweis, wenn die Erkennung nicht arbeiten kann: Kamera fehlt oder wurde unterbrochen, oder es ist nicht kalibriert. */
export function BoardProblemBadge({ onClick }: { onClick: () => void }) {
  const status = useCalibStatus()
  if (!status) return null

  let text: string | null = null
  const dead = status.cameras.filter((c) => c.alive === false)
  if (status.pipelineError || dead.length > 0) {
    text = dead.length > 0 ? `Kamera ausgefallen: ${dead.map((c) => c.name).join(', ')}` : 'Kamera nicht verfügbar'
  }
  if (!text && !status.calibrated) text = 'Nicht kalibriert'
  if (!text) return null

  return (
    <button className={styles.badge} role="status" onClick={onClick} title="Zur Kalibrierung / Kameraprüfung">
      {text}
    </button>
  )
}
