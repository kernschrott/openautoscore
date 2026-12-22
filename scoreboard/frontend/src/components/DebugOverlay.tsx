import { useEffect, useRef, useState } from 'react'
import type { ImgHTMLAttributes } from 'react'
import { getCalibStatus, getDebugMessages, liveUrl, type DebugMessage } from '../api/boardApi'
import { useDebugMode } from '../hooks/useDebugMode'
import { useSettings } from '../hooks/useSettings'
import styles from './DebugOverlay.module.css'

const POLL_MS = 1000
const MAX_SHOWN = 6
const FADE_MS = 30000
const FRAME_MS = 400

/** Kamerabild mit Overlay: holt das nächste Einzelbild erst, wenn das vorige geladen ist. Bewusst kein MJPEG-Strom:
 * der hielte je Kamera eine HTTP/1.1-Verbindung dauerhaft offen (Browser erlauben nur ca. 6 je Server) und blockierte
 * andere Anfragen, etwa das Starten eines Matches. */
function LiveImage({ cam, ...rest }: { cam: number } & Omit<ImgHTMLAttributes<HTMLImageElement>, 'src'>) {
  const [src, setSrc] = useState(() => liveUrl(cam, Date.now()))
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  const next = () => {
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setSrc(liveUrl(cam, Date.now())), document.hidden ? 2000 : FRAME_MS)
  }
  return <img {...rest} src={src} onLoad={next} onError={next} />
}

interface Shown extends DebugMessage {
  at: number
}

/** Debug-Modus: Diagnose-Meldungen der Erkennung (warum fehlt eine Kamera, Takeout ...) und optional die Live-Bilder
 * der Kameras mit Overlay, unten links über dem Spiel. */
export function DebugOverlay() {
  const debug = useDebugMode()
  const { debugCams } = useSettings()
  const enabled = debug?.enabled ?? false
  const [shown, setShown] = useState<Shown[]>([])
  const [collapsed, setCollapsed] = useState(false)
  const [camIds, setCamIds] = useState<number[]>([])
  const [big, setBig] = useState<number | null>(null)
  const last = useRef(0)

  useEffect(() => {
    if (!enabled) return
    let stopped = false
    async function poll() {
      try {
        const res = await getDebugMessages(last.current)
        if (stopped) return
        // Dienst neu gestartet (IDs beginnen von vorn): Zähler zurücksetzen
        if (res.last < last.current) last.current = 0
        else last.current = res.last
        if (res.messages.length) {
          const now = Date.now()
          setShown((prev) => [...prev, ...res.messages.map((m) => ({ ...m, at: now }))].slice(-MAX_SHOWN))
        }
      } catch {
        // Dienst gerade nicht erreichbar: beim nächsten Takt erneut versuchen
      }
    }
    void poll()
    const timer = setInterval(poll, POLL_MS)
    return () => {
      stopped = true
      clearInterval(timer)
    }
  }, [enabled])

  // Ältere Meldungen ausblenden
  useEffect(() => {
    if (!shown.length) return
    const timer = setInterval(() => setShown((prev) => prev.filter((m) => Date.now() - m.at < FADE_MS)), 2000)
    return () => clearInterval(timer)
  }, [shown.length])

  useEffect(() => {
    if (!enabled || !debugCams) return
    getCalibStatus()
      .then((s) => setCamIds(s.cameras.map((c) => c.id)))
      .catch(() => setCamIds([]))
  }, [enabled, debugCams])

  if (!enabled) return null
  const showCams = debugCams && !collapsed && camIds.length > 0

  return (
    <div className={styles.panel} role="log" aria-label="Debug-Meldungen der Erkennung">
      <div className={styles.header}>
        <span>Erkennung</span>
        <button className={styles.toggle} onClick={() => setCollapsed((c) => !c)} aria-label="Panel ein-/ausklappen">
          {collapsed ? '▴' : '▾'}
        </button>
      </div>
      {!collapsed && (
        <>
          {showCams && (
            <div className={styles.cams}>
              {big !== null ? (
                <LiveImage
                  cam={big}
                  className={styles.big}
                  alt={`Kamera ${big}`}
                  title="Klicken zum Verkleinern"
                  onClick={() => setBig(null)}
                />
              ) : (
                camIds.map((id) => (
                  <LiveImage
                    key={id}
                    cam={id}
                    className={styles.thumb}
                    alt={`Kamera ${id}`}
                    title="Klicken zum Vergrößern"
                    onClick={() => setBig(id)}
                  />
                ))
              )}
            </div>
          )}
          <ul className={styles.list}>
            {shown.length === 0 && <li className={styles.empty}>Noch keine Meldungen</li>}
            {shown.map((m) => (
              <li key={m.id} className={m.level === 'unsure' ? styles.unsure : m.level === 'warn' ? styles.warn : undefined}>
                <span className={styles.time}>{m.time}</span> {m.level === 'unsure' && <span aria-label="unsicher">⚠ </span>}
                {m.text}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
