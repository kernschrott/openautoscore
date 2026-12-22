import styles from './StartMenu.module.css'

export function StartMenu({
  onNewGame,
  onPlayers,
  onTournaments,
  onSettings,
  onCalibration,
}: {
  onNewGame: () => void
  onPlayers: () => void
  onTournaments: () => void
  onSettings: () => void
  onCalibration: () => void
}) {
  return (
    <div className={styles.page}>
      <div className={styles.hero}>
        <img src="/logo.svg" alt="" className={styles.logo} />
        <p className={styles.wordmark}>OFFLINE</p>
        <p className={styles.tagline}>Cloudfree Scoreboard</p>
      </div>

      <div className={styles.menu}>
        <button className={`${styles.menuBtn} ${styles.primary}`} onClick={onNewGame}>
          Neues Spiel
        </button>
        <button className={styles.menuBtn} onClick={onTournaments}>
          Turniere
        </button>
        <button className={styles.menuBtn} onClick={onPlayers}>
          Spieler verwalten
        </button>
        <button className={styles.menuBtn} onClick={onSettings}>
          Einstellungen
        </button>
        <button className={styles.menuBtn} onClick={onCalibration}>
          Kalibrierung
        </button>
      </div>
    </div>
  )
}
