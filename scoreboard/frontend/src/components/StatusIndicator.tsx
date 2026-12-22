import { useBackendStatus, type BackendStatus } from '../hooks/useBackendStatus'
import styles from './StatusIndicator.module.css'

const LABELS: Record<BackendStatus, string> = {
  connecting: 'Backend: Verbindung wird aufgebaut …',
  online: 'Backend: Verbunden',
  'board-offline': 'Backend: Verbunden, aber keine Verbindung zum Board',
  'board-stopped': 'Backend: Verbunden, Board-Dienst ist beendet',
  'board-changing': 'Backend: Verbunden, Board-Dienst startet/stoppt gerade',
  offline: 'Backend: Nicht erreichbar',
}

const DOT_CLASS: Record<BackendStatus, string> = {
  connecting: styles.warning,
  online: styles.success,
  'board-offline': styles.warning,
  'board-stopped': styles.danger,
  'board-changing': styles.warning,
  offline: styles.danger,
}

export function StatusIndicator() {
  const status = useBackendStatus()
  return (
    <div className={styles.indicator} role="status" title={LABELS[status]} aria-label={LABELS[status]}>
      <span className={`${styles.dot} ${DOT_CLASS[status]}`} />
    </div>
  )
}
