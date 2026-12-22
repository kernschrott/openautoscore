import { useEffect } from 'react'
import type { EventLogEntry } from '../hooks/useLiveMatch'
import styles from './LogOverlay.module.css'

/** Ereignis-Log als Overlay-Fenster über dem Spiel. Schließt per Klick auf den
 * Hintergrund, ✕ oder Esc. */
export function LogOverlay({ entries, onClose }: { entries: EventLogEntry[]; onClose: () => void }) {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className={styles.overlay} onClick={onClose}>
      <div className={styles.panel} role="dialog" aria-label="Log" onClick={(e) => e.stopPropagation()}>
        <div className={styles.header}>
          <p className={styles.title}>Log</p>
          <button className={styles.closeBtn} onClick={onClose} aria-label="Log schließen" title="Schließen (Esc)">
            ✕
          </button>
        </div>
        <ul className={styles.log}>
          {[...entries].reverse().map((entry) => (
            <li
              key={entry.id}
              className={`${styles.logItem} ${entry.isCheckout ? styles.checkout : ''} ${entry.isBust ? styles.bust : ''}`}
            >
              {entry.text}
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
