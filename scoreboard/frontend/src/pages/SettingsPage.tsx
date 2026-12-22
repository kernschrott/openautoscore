import { useState } from 'react'
import { SegmentedControl } from '../components/SegmentedControl'
import { setTheme, useTheme } from '../hooks/useTheme'
import { THEMES } from '../themes'
import { toggleDebug, useDebugMode } from '../hooks/useDebugMode'
import { updateSettings, useSettings } from '../hooks/useSettings'
import styles from './SettingsPage.module.css'

export function SettingsPage({ onBack }: { onBack: () => void }) {
  const settings = useSettings()
  const debug = useDebugMode()
  const theme = useTheme()
  const [debugError, setDebugError] = useState<string | null>(null)

  return (
    <div className={styles.page}>
      <button className={styles.backBtn} onClick={onBack}>
        ← Zurück
      </button>
      <p className={styles.title}>EINSTELLUNGEN</p>

      <div className={styles.section}>
        <span className={styles.rowLabel}>Design</span>
        <span className={styles.rowHint}>Gilt nur für dieses Gerät. Retro und Cyberpunk haben ein eigenes Live-Scoreboard.</span>
        <SegmentedControl
          name="Design"
          variant="cards"
          value={theme}
          onChange={setTheme}
          options={THEMES.map((t) => ({ value: t.id, label: t.label, sublabel: t.description }))}
        />
      </div>

      <label className={styles.row}>
        <span className={styles.rowText}>
          <span className={styles.rowLabel}>Erfolge & Banner</span>
          <span className={styles.rowHint}>
            180, Ton, Hat Trick, High Finish, 9-Darter u. a. im laufenden X01-Spiel einblenden
          </span>
        </span>
        <input
          type="checkbox"
          role="switch"
          className={styles.switch}
          checked={settings.achievementsEnabled}
          onChange={(e) => updateSettings({ achievementsEnabled: e.target.checked })}
        />
      </label>

      {debug && (
        <label className={styles.row}>
          <span className={styles.rowText}>
            <span className={styles.rowLabel}>Debug-Modus (Erkennung mitschreiben)</span>
            <span className={styles.rowHint}>
              Korrigierte Darts werden mit den Kamerabildern gespeichert{debug.sample > 0 ? `, dazu jeder ${debug.sample}. unkorrigierte als Stichprobe` : ''}.
              Danach mit scripts/corrections.py auswerten. Nach dem Testen wieder ausschalten.
            </span>
            {debugError && <span className={styles.rowHint}>{debugError}</span>}
          </span>
          <input
            type="checkbox"
            role="switch"
            className={styles.switch}
            checked={debug.enabled}
            onChange={(e) => {
              setDebugError(null)
              toggleDebug(e.target.checked).catch(() => setDebugError('Erkennungsdienst nicht erreichbar'))
            }}
          />
        </label>
      )}

      {debug?.enabled && (
        <label className={styles.row}>
          <span className={styles.rowText}>
            <span className={styles.rowLabel}>Kamerabilder mit Overlay</span>
            <span className={styles.rowHint}>
              Zeigt im Debug-Panel die Live-Bilder der Kameras mit Ringen und erkannten Spitzen. Kostet etwas
              Rechenleistung am Erkennungs-PC.
            </span>
          </span>
          <input
            type="checkbox"
            role="switch"
            className={styles.switch}
            checked={settings.debugCams}
            onChange={(e) => updateSettings({ debugCams: e.target.checked })}
          />
        </label>
      )}
    </div>
  )
}
