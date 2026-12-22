import { useDebugMode } from '../hooks/useDebugMode'
import styles from './DebugBadge.module.css'

/** Hinweis, solange der Debug-Modus der Erkennung mitschreibt (nicht vergessen, ihn wieder auszuschalten). */
export function DebugBadge() {
  const debug = useDebugMode()
  if (!debug?.enabled) return null
  return (
    <div className={styles.badge} role="status" title="Debug-Modus: Korrekturen werden samt Kamerabildern gespeichert">
      DEBUG
    </div>
  )
}
