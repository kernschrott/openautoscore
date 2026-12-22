import { useCallback, useEffect, useRef, useState } from 'react'
import type { MouseEvent } from 'react'
import {
  blobsUrl,
  captureReference,
  emptyUrl,
  getCalibStatus,
  overlayUrl,
  previewUrl,
  probePoint,
  runCalibration,
  setDevice,
  setLabel20,
  type CalibCamera,
  type CalibDevice,
  type CalibStatus,
} from '../api/boardApi'
import styles from './CalibrationPage.module.css'

function deviceLabel(d: CalibDevice, status: CalibStatus): string {
  // Die Kameras heißen oft gleich: der USB-Port (fest je Steckplatz) und das Gerät unterscheiden sie.
  const port = d.path.match(/usb-(\d+:[\d.]+)/)?.[1]
  const user = status.cameras.find((c) => c.device === d.path)
  return [d.name || 'Kamera', d.node.replace('/dev/', ''), port ? `Port ${port}` : null, user ? `→ ${user.name}` : null]
    .filter(Boolean)
    .join(' · ')
}

function reportText(cam: CalibCamera): string {
  const r = cam.report
  if (!r || r.mean_mm === null || r.std_mm === null) return 'noch nicht kalibriert'
  return `${r.ok === false ? 'UNSICHER · ' : ''}Ringkanten im Mittel ${r.mean_mm >= 0 ? '+' : ''}${r.mean_mm.toFixed(1)} mm, Streuung ${r.std_mm.toFixed(1)} mm`
}

// Rückfall: die Drehung ließ sich nicht automatisch erkennen, die Kamera braucht einen Klick auf die 20.
const needsClick = (cam: CalibCamera) => cam.rotation === 'missing' || cam.rotation === 'click_bad'

function RotationBadge({ cam, fixed }: { cam: CalibCamera; fixed: boolean }) {
  switch (cam.rotation) {
    case 'auto':
      return <span className={`${styles.badge} ${styles.badgeOk}`}>✓ Drehung automatisch</span>
    case 'click':
      return (
        <span className={`${styles.badge} ${styles.badgeOk} ${fixed ? styles.pop : ''}`}>✓ Drehung per Klick</span>
      )
    case 'missing':
      return <span className={`${styles.badge} ${styles.badgeTodo}`}>Auf die 20 tippen</span>
    case 'click_bad':
      return <span className={`${styles.badge} ${styles.badgeTodo}`}>Nochmal auf die 20 tippen</span>
    default:
      return null
  }
}

export function CalibrationPage({ onBack }: { onBack: () => void }) {
  const [status, setStatus] = useState<CalibStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [showOverlay, setShowOverlay] = useState(false)
  const [liveOverlay, setLiveOverlay] = useState(false)
  const [showBlobs, setShowBlobs] = useState(false)
  const [probes, setProbes] = useState<Record<number, string>>({})
  const [nonce, setNonce] = useState(0)
  // Kameras, deren Gerät gewechselt wurde: das alte Referenzbild passt nicht mehr
  const [changed, setChanged] = useState<number[]>([])
  // Klick auf die 20, der gerade geprüft wird (Marker sofort zeigen, nicht erst nach der Kalibrierung)
  const [pending, setPending] = useState<{ id: number; x: number; y: number } | null>(null)
  // Kamera, bei der die 20 bewusst neu gesetzt wird (auch wenn ihre Drehung schon stimmt)
  const [picking, setPicking] = useState<number | null>(null)
  // Kameras, deren Klick gerade gepasst hat (kurze Bestätigung), und "alles fertig" nach dem letzten Klick
  const [fixed, setFixed] = useState<number[]>([])
  const [done, setDone] = useState(false)
  const fixedTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    getCalibStatus()
      .then(setStatus)
      .catch(() => setError('Erkennungsdienst nicht erreichbar'))
  }, [])

  useEffect(() => {
    // Live-Overlay: Standbild jede Sekunde neu laden
    if (!liveOverlay) return
    const t = setInterval(() => setNonce((n) => n + 1), 1000)
    return () => clearInterval(t)
  }, [liveOverlay])

  useEffect(() => () => {
    if (fixedTimer.current) clearTimeout(fixedTimer.current)
  }, [])

  const run = useCallback(async (action: () => Promise<CalibStatus>) => {
    setBusy(true)
    setError(null)
    try {
      const next = await action()
      setStatus(next)
      setNonce((n) => n + 1)
      return next
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Aktion fehlgeschlagen')
      return null
    } finally {
      setBusy(false)
      setPending(null)
    }
  }, [])

  async function pick20(cam: CalibCamera, x: number, y: number) {
    const wasMissing = status?.cameras.filter(needsClick).map((c) => c.id) ?? []
    const wasCalibrated = status?.calibrated ?? false
    setPending({ id: cam.id, x, y })
    setDone(false)
    const next = await run(() => setLabel20(cam.id, x, y))
    if (!next) return
    const nowCam = next.cameras.find((c) => c.id === cam.id)
    if (nowCam?.rotation === 'click' && (wasMissing.includes(cam.id) || picking === cam.id)) {
      setFixed((f) => [...new Set([...f, cam.id])])
      if (fixedTimer.current) clearTimeout(fixedTimer.current)
      fixedTimer.current = setTimeout(() => setFixed([]), 2500)
    }
    if (nowCam && !needsClick(nowCam)) setPicking(null)
    if (next.calibrated && (!wasCalibrated || picking === cam.id)) {
      // Letzter fehlender Klick gesetzt: gleich das Ergebnis zeigen, das ist die eigentliche Prüfung
      setShowOverlay(true)
      setDone(true)
    }
  }

  function handlePick(cam: CalibCamera, e: MouseEvent<HTMLImageElement>) {
    if (!status || busy) return
    const rect = e.currentTarget.getBoundingClientRect()
    // Anzeigegröße -> Pixel des Kamerabilds (label20 ist auf status.width x status.height bezogen)
    const x = ((e.clientX - rect.left) / rect.width) * status.width
    const y = ((e.clientY - rect.top) / rect.height) * status.height
    if (pickMode(cam)) {
      void pick20(cam, Math.round(x), Math.round(y))
      return
    }
    if (showOverlay && calibrated) {
      // Prüfklick: Feld und Radius an dieser Stelle laut Kalibrierung
      probePoint(cam.id, x, y)
        .then((r) => setProbes((p) => ({ ...p, [cam.id]: `${r.segment} (${r.radius_mm} mm)` })))
        .catch(() => setProbes((p) => ({ ...p, [cam.id]: 'nicht kalibriert' })))
    }
  }

  async function handleDevice(cam: CalibCamera, device: string) {
    const other = status?.cameras.find((c) => c.id !== cam.id && c.device === device)
    await run(() => setDevice(cam.id, device))
    setChanged((prev) => [...new Set([...prev, cam.id, ...(other ? [other.id] : [])])])
  }

  const calibrated = status?.calibrated ?? false
  const live = status?.source === 'live'
  const missing = status?.cameras.filter(needsClick) ?? []
  // Klick setzt die 20: bei Rückfall, beim bewussten Neusetzen, und solange noch nie kalibriert wurde.
  // Bei automatischer Drehung zählt der Klick nicht (die Automatik hat Vorrang), dann kein Klickmodus.
  const pickMode = (cam: CalibCamera) => needsClick(cam) || picking === cam.id || (!calibrated && cam.rotation == null)

  function imageFor(cam: CalibCamera): { src: string; caption: string } {
    if (pickMode(cam) && cam.hasEmpty) return { src: emptyUrl(cam.id, nonce), caption: 'Referenzbild (leeres Board)' }
    if (showBlobs && cam.hasEmpty) return { src: blobsUrl(cam.id, nonce), caption: 'Referenzbild mit erkannten Blöcken' }
    if (showOverlay && calibrated)
      return {
        src: overlayUrl(cam.id, nonce, liveOverlay),
        caption: liveOverlay
          ? 'Overlay auf dem aktuellen Kamerabild (muss auf den Ringen liegen, sonst hat sich Kamera oder Board bewegt)'
          : 'Overlay: Ringe und Zahlen müssen auf dem Board liegen',
      }
    return { src: previewUrl(cam.id), caption: 'Live' }
  }

  return (
    <div className={styles.page}>
      <button className={styles.backBtn} onClick={onBack}>
        ← Zurück
      </button>
      <p className={styles.title}>KALIBRIERUNG</p>

      <p className={styles.hint}>
        Board <strong>leer</strong> machen (keine Darts, keine Hand), normales Licht, dann „Referenzbild aufnehmen“.
        Die Drehung jeder Kamera wird automatisch erkannt. Klappt das bei einer Kamera nicht, wirst du dort gebeten,
        einmal auf die aufgedruckte <strong>20</strong> zu tippen. Danach im Overlay prüfen: Ringe und Zahlen müssen auf
        dem Board liegen, ein Tipp auf die Triple-20 muss T20 ergeben.
      </p>

      {status && missing.length > 0 && (
        <div className={styles.callout} role="status">
          <span className={styles.calloutIcon} aria-hidden>
            20
          </span>
          <div>
            <p className={styles.calloutTitle}>
              {missing.length === 1 ? 'Noch ein Tipp' : `Noch ${missing.length} Tipps`}, dann ist die Kalibrierung fertig
            </p>
            <p className={styles.calloutText}>
              Bei {missing.map((c) => c.name).join(', ')} ließ sich die Drehung nicht automatisch erkennen (z.B. anderes
              Board-Modell). Tippe im markierten Bild genau auf die aufgedruckte <strong>20</strong> am Rand des Boards.
            </p>
          </div>
        </div>
      )}
      {done && calibrated && missing.length === 0 && (
        <div className={`${styles.callout} ${styles.calloutDone}`} role="status">
          <span className={`${styles.calloutIcon} ${styles.calloutIconDone}`} aria-hidden>
            ✓
          </span>
          <div>
            <p className={styles.calloutTitle}>Kalibrierung fertig</p>
            <p className={styles.calloutText}>
              Prüfe kurz das Overlay: Ringe und Zahlen liegen auf dem Board? Ein Tipp auf die Triple-20 zeigt T20.
            </p>
          </div>
          <button className={styles.calloutClose} onClick={() => setDone(false)} aria-label="Schließen">
            ×
          </button>
        </div>
      )}
      {status && !calibrated && missing.length === 0 && (
        <p className={styles.warning}>Noch nicht kalibriert. Board leeren und „Referenzbild aufnehmen“ wählen.</p>
      )}
      {error && <p className={styles.error}>{error}</p>}
      {status?.pipelineError && <p className={styles.error}>Kamera-Fehler: {status.pipelineError}</p>}
      {changed.length > 0 && (
        <p className={styles.warning}>
          Kamera gewechselt: Board leer machen und das Referenzbild neu aufnehmen, sonst passt die Kalibrierung nicht.
        </p>
      )}

      <div className={styles.actions}>
        <button className={styles.primary} disabled={busy || !status} onClick={async () => {
            setDone(false)
            await run(captureReference)
            setChanged([])
          }}>
          Referenzbild aufnehmen (Board leer)
        </button>
        <button disabled={busy || !status} onClick={() => run(runCalibration)}>
          Neu kalibrieren
        </button>
        <label className={styles.toggle}>
          <input
            type="checkbox"
            checked={showOverlay}
            disabled={!calibrated}
            onChange={(e) => {
              setShowOverlay(e.target.checked)
              if (!e.target.checked) setLiveOverlay(false)
            }}
          />
          Overlay anzeigen
        </label>
        <label className={styles.toggle}>
          <input
            type="checkbox"
            checked={liveOverlay}
            disabled={!calibrated || !live}
            title={live ? 'Ringe über dem aktuellen Kamerabild' : 'Nur im Live-Betrieb'}
            onChange={(e) => {
              setLiveOverlay(e.target.checked)
              if (e.target.checked) setShowOverlay(true)
            }}
          />
          Overlay auf Live-Bild
        </label>
        <label className={styles.toggle}>
          <input type="checkbox" checked={showBlobs} onChange={(e) => setShowBlobs(e.target.checked)} />
          Erkannte grüne Blöcke anzeigen
        </label>
        {busy && (
          <span className={styles.busy} role="status">
            <span className={styles.spinner} aria-hidden /> Kalibriere … das dauert ein paar Sekunden
          </span>
        )}
      </div>

      <div className={styles.cams}>
        {status?.cameras.map((cam) => {
          const todo = needsClick(cam)
          const picks = pickMode(cam)
          const img = imageFor(cam)
          const marker =
            pending?.id === cam.id
              ? { x: pending.x, y: pending.y, pending: true }
              : picks && cam.label20 && cam.rotation !== 'click_bad'
                ? { x: cam.label20[0], y: cam.label20[1], pending: false }
                : null
          return (
            <div
              key={cam.id}
              className={`${styles.cam} ${todo ? styles.camTodo : ''} ${fixed.includes(cam.id) ? styles.camFixed : ''}`}
            >
              <div className={styles.camHead}>
                <p className={styles.camName}>
                  {cam.name} <span className={styles.camMeta}>(Kamera {cam.id})</span>
                </p>
                <RotationBadge cam={cam} fixed={fixed.includes(cam.id)} />
              </div>
              <select
                className={styles.select}
                value={cam.device}
                disabled={busy || !live}
                title={live ? 'Kamera für diese Position wählen' : 'Nur im Live-Betrieb'}
                onChange={(e) => void handleDevice(cam, e.target.value)}
              >
                {status.devices.map((d) => (
                  <option key={d.path} value={d.path}>
                    {deviceLabel(d, status)}
                  </option>
                ))}
              </select>
              {todo && (
                <p className={styles.pickPrompt}>
                  {cam.rotation === 'click_bad'
                    ? 'Der Klick passt nicht zur 20. Tippe genau auf die aufgedruckte Zahl 20.'
                    : 'Tippe im Bild auf die aufgedruckte 20.'}
                </p>
              )}
              {picking === cam.id && !todo && (
                <p className={styles.pickPrompt}>
                  Tippe im Bild auf die aufgedruckte 20.{' '}
                  <button className={styles.linkBtn} onClick={() => setPicking(null)}>
                    Abbrechen
                  </button>
                </p>
              )}
              <div className={`${styles.imageWrap} ${picks ? styles.imagePick : ''} ${todo ? styles.imageTodo : ''}`}>
                <img
                  className={styles.image}
                  src={img.src}
                  alt={`Kamera ${cam.name}`}
                  title={picks ? 'Auf die aufgedruckte 20 tippen' : showOverlay && calibrated ? 'Tipp zeigt das Feld an dieser Stelle' : undefined}
                  onClick={(e) => handlePick(cam, e)}
                />
                {marker && status && (
                  <span
                    className={`${styles.marker} ${marker.pending ? styles.markerPending : ''}`}
                    style={{ left: `${(marker.x / status.width) * 100}%`, top: `${(marker.y / status.height) * 100}%` }}
                    aria-hidden
                  />
                )}
              </div>
              <p className={styles.camMeta}>
                {pending?.id === cam.id ? 'Prüfe den Klick …' : img.caption}
                {cam.rotation === 'click' && picking !== cam.id && (
                  <>
                    {' · '}
                    <button className={styles.linkBtn} disabled={busy} onClick={() => setPicking(cam.id)}>
                      20 neu setzen
                    </button>
                  </>
                )}
              </p>
              <p className={styles.camMeta}>
                {cam.hasEmpty ? 'Referenzbild vorhanden' : 'Referenzbild fehlt'} · {reportText(cam)}
              </p>
              {cam.report?.ok === false && (
                <p className={styles.warning}>
                  Kalibrierung unsicher: Treffer können falsch eingetragen werden. Referenzbild neu aufnehmen, die
                  grünen Blöcke und die Lage der 20 prüfen.
                </p>
              )}
              {probes[cam.id] && <p className={styles.camMeta}>Prüfklick: {probes[cam.id]}</p>}
            </div>
          )
        })}
      </div>
    </div>
  )
}
