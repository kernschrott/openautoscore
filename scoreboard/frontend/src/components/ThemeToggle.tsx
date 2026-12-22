import { setTheme, useTheme } from '../hooks/useTheme'
import styles from './ThemeToggle.module.css'

/** Schneller Hell/Dunkel-Schalter oben links, nur im Standard-Theme. Alle Themes: Einstellungen. */
export function ThemeToggle() {
  const theme = useTheme()
  if (theme !== 'dark' && theme !== 'light') return null
  const label = theme === 'dark' ? 'Zum hellen Design wechseln' : 'Zum dunklen Design wechseln'
  return (
    <button className={styles.toggle} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} aria-label={label} title={label}>
      {theme === 'dark' ? '☀' : '☾'}
    </button>
  )
}
