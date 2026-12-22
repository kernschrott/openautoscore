import { useId, useRef, useState, type MouseEvent, type PointerEvent, type ReactNode } from 'react'
import type { Throw } from '../types'
import { ORDER, R_BULL, R_DOUBLE, R_OUTER_BULL, R_TRIPLE, segmentAt, type BoardHit } from '../utils/dartboard'
import styles from './DartBoard.module.css'

// Eine Einheit = 1 % des Scheibenradius: SVG-Text in winzigen Einheiten würde
// von der Mindestschriftgröße des Browsers geklemmt.
const U = 100
const R_NUMBERS = 113
const VIEW = 127
// Zoom auf die Treffer: Rand um die Darts und kleinster Ausschnitt (halbe Kantenlänge, Einheiten wie oben).
const ZOOM_PAD = 22
const ZOOM_MIN_HALF = 28
// Ab dieser Bewegung (Bildschirmpixel) ist ein Druck auf den Marker ein Ziehen, sonst ein Antippen.
const DRAG_START_PX = 5

const RINGS = [
  { kind: 'inner', from: R_OUTER_BULL * U, to: R_TRIPLE[0] * U },
  { kind: 'triple', from: R_TRIPLE[0] * U, to: R_TRIPLE[1] * U },
  { kind: 'outer', from: R_TRIPLE[1] * U, to: R_DOUBLE[0] * U },
  { kind: 'double', from: R_DOUBLE[0] * U, to: R_DOUBLE[1] * U },
] as const

function polar(r: number, deg: number): [number, number] {
  const rad = (deg * Math.PI) / 180
  return [r * Math.sin(rad), -r * Math.cos(rad)]
}

function sectorPath(index: number, from: number, to: number): string {
  const a0 = index * 18 - 9
  const a1 = index * 18 + 9
  const [x0, y0] = polar(to, a0)
  const [x1, y1] = polar(to, a1)
  const [x2, y2] = polar(from, a1)
  const [x3, y3] = polar(from, a0)
  return `M${x0} ${y0} A${to} ${to} 0 0 1 ${x1} ${y1} L${x2} ${y2} A${from} ${from} 0 0 0 ${x3} ${y3} Z`
}

/** Mitte des Segments eines (manuell gesetzten) Darts - ohne echte Koordinaten. */
function segmentCenter(segment: Throw['segment']): [number, number] | null {
  const { name, multiplier } = segment
  if (name === 'DB') return [0, 0]
  if (name === 'SB') return polar(6.5, 0)
  const number = Number(/^[SDT](\d+)$/.exec(name)?.[1])
  const index = ORDER.indexOf(number)
  if (multiplier === 0 || index < 0) return null
  const r = multiplier === 3 ? 60.5 : multiplier === 2 ? 97.7 : 79
  return polar(r, index * 18)
}

function dartPosition(t: Throw): { x: number; y: number; exact: boolean } | null {
  if (t.coords) return { x: t.coords.x * U, y: -t.coords.y * U, exact: true }
  const center = segmentCenter(t.segment)
  return center ? { x: center[0], y: center[1], exact: false } : null
}

/** Ausschnitt um die Darts: Mitte (cx, cy) und Vergrößerung k (1 = ganze Scheibe). */
function zoomView(throws: (Throw | null)[]): { cx: number; cy: number; k: number } {
  const pts = throws.flatMap((t) => (t ? [dartPosition(t)] : [])).filter((p) => p !== null)
  if (pts.length === 0) return { cx: 0, cy: 0, k: 1 }
  const xs = pts.map((p) => p.x)
  const ys = pts.map((p) => p.y)
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2
  const spread = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) / 2
  const half = Math.min(VIEW, Math.max(ZOOM_MIN_HALF, spread + ZOOM_PAD))
  return { cx, cy, k: VIEW / half }
}

interface Drag {
  index: number
  pointerId: number
  startX: number
  startY: number
  /** Board-Einheiten (wie dartPosition), null solange noch nicht gezogen wird. */
  x: number | null
  y: number | null
  /** Losgelassen: Vorschau bleibt stehen, bis das Board den korrigierten Dart schickt. */
  released: boolean
  source: Throw
}

interface DartBoardProps {
  throws: (Throw | null)[]
  /** Zum Korrigieren ausgewählter Dart (0-2). */
  selectedIndex?: number | null
  /** Tippen auf einen gesetzten Dart wählt ihn zum Korrigieren aus. */
  onSelectDart?: (index: number) => void
  /** Dart auf ein anderes Feld ziehen: Zielfeld samt Punkt (Board-Koordinaten). */
  onMoveDart?: (index: number, hit: BoardHit, coords: { x: number; y: number }) => void
  /** Auf den Bereich der Treffer zoomen (sonst ganze Scheibe). */
  zoomToDarts?: boolean
  /** Tippen auf die Scheibe: getroffenes Feld samt Tippunkt (Board-Koordinaten). */
  onPick?: (hit: BoardHit, coords: { x: number; y: number }) => void
  /** Takeout aktiv: gelber Rahmen um die Scheibe. */
  takeout?: boolean
  /** SVG-Elemente über der Scheibe, im selben Koordinatensystem (1 Einheit = 1 % des Scheibenradius, y nach unten), z.B. die Heatmap. */
  overlay?: ReactNode
  /** Darts der Aufnahme einzeichnen (Standard); die Heatmap schaltet sie ab. */
  showDarts?: boolean
  /** Eigene Klasse, z.B. um die Maximalgröße zu überschreiben. */
  className?: string
  ariaLabel?: string
}

/** Virtuelle Dartscheibe: zeigt die Darts der laufenden Aufnahme live an der
 * Stelle, an der sie laut Board stecken, und nimmt Korrekturen per Tippen
 * entgegen. Korrigierte Darts ohne Tippunkt erscheinen als gestrichelter Ring
 * in der Segmentmitte. */
export function DartBoard({
  throws,
  selectedIndex = null,
  onSelectDart,
  onMoveDart,
  zoomToDarts = false,
  onPick,
  takeout = false,
  overlay,
  showDarts = true,
  className = '',
  ariaLabel = 'Virtuelle Dartscheibe mit den Darts der laufenden Aufnahme',
}: DartBoardProps) {
  const lastIndex = throws.reduce((last, t, i) => (t ? i : last), -1)
  const svgRef = useRef<SVGSVGElement>(null)
  const clipId = useId()
  const [drag, setDrag] = useState<Drag | null>(null)
  const view = zoomToDarts ? zoomView(throws) : { cx: 0, cy: 0, k: 1 }
  // Nach dem Loslassen bleibt der Marker am Ziel, bis die Korrektur zurückkommt (neues Throw-Objekt).
  const shown = drag && (!drag.released || throws[drag.index] === drag.source) ? drag : null

  /** Bildschirmpunkt -> Board-Einheiten (1 = 1 % des Radius, y nach unten), Zoom eingerechnet. */
  function toBoard(clientX: number, clientY: number): { x: number; y: number } | null {
    const svg = svgRef.current
    const ctm = svg?.getScreenCTM()
    if (!svg || !ctm) return null
    const point = svg.createSVGPoint()
    point.x = clientX
    point.y = clientY
    const local = point.matrixTransform(ctm.inverse())
    return { x: local.x / view.k + view.cx, y: local.y / view.k + view.cy }
  }

  function handleClick(e: MouseEvent<SVGSVGElement>) {
    if (!onPick) return
    const p = toBoard(e.clientX, e.clientY)
    if (!p) return
    const x = p.x / U
    const y = -p.y / U
    if (Math.hypot(x, y) > VIEW / U) return
    onPick(segmentAt(x, y), { x, y })
  }

  function handlePointerDown(e: PointerEvent<SVGGElement>, index: number, t: Throw) {
    if (!onSelectDart && !onMoveDart) return
    e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    setDrag({ index, pointerId: e.pointerId, startX: e.clientX, startY: e.clientY, x: null, y: null, released: false, source: t })
  }

  function handlePointerMove(e: PointerEvent<SVGGElement>) {
    if (!drag || drag.released || e.pointerId !== drag.pointerId || !onMoveDart) return
    if (drag.x === null && Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) < DRAG_START_PX) return
    const p = toBoard(e.clientX, e.clientY)
    if (p) setDrag({ ...drag, x: p.x, y: p.y })
  }

  function handlePointerUp(e: PointerEvent<SVGGElement>) {
    if (!drag || drag.released || e.pointerId !== drag.pointerId) return
    if (drag.x === null || drag.y === null) {
      setDrag(null)
      onSelectDart?.(drag.index)
      return
    }
    const x = drag.x / U
    const y = -drag.y / U
    setDrag({ ...drag, released: true })
    onMoveDart?.(drag.index, segmentAt(x, y), { x, y })
  }

  return (
    <svg
      ref={svgRef}
      className={`${styles.board} ${onPick ? styles.clickable : ''} ${className}`}
      viewBox={`${-VIEW} ${-VIEW} ${VIEW * 2} ${VIEW * 2}`}
      role="img"
      aria-label={ariaLabel}
      onClick={handleClick}
    >
      <clipPath id={clipId}>
        <circle r={VIEW} />
      </clipPath>
      <g clipPath={`url(#${clipId})`}>
      {/* Zoom per CSS-Transform: gleitet weich, die Darts behalten ihre Bildschirmgröße (Gegen-Skalierung). */}
      <g className={styles.zoom} style={{ transform: `scale(${view.k}) translate(${-view.cx}px, ${-view.cy}px)` }}>
      <circle r={120} className={styles.backdrop} />
      {ORDER.map((number, i) => (
        <g key={number}>
          {RINGS.map((ring) => (
            <path
              key={ring.kind}
              d={sectorPath(i, ring.from, ring.to)}
              className={styles[`${ring.kind}${i % 2 === 0 ? 'Even' : 'Odd'}` as keyof typeof styles]}
            />
          ))}
          <text x={polar(R_NUMBERS, i * 18)[0]} y={polar(R_NUMBERS, i * 18)[1]} className={styles.number}>
            {number}
          </text>
        </g>
      ))}
      <circle r={R_OUTER_BULL * U} className={styles.outerBull} />
      <circle r={R_BULL * U} className={styles.bull} />

      {overlay}

      {showDarts &&
        throws.map((t, i) => {
          if (!t) return null
          const dragged = shown?.index === i && shown.x !== null && shown.y !== null
          const pos = dragged ? { x: shown.x!, y: shown.y!, exact: true } : dartPosition(t)
          if (!pos) return null
          const classes = [
            styles.dart,
            pos.exact ? '' : styles.dartApprox,
            t.overridden ? styles.dartManual : '',
            t.ignored ? styles.dartIgnored : '',
            i === lastIndex ? styles.dartLatest : '',
            i === selectedIndex ? styles.dartSelected : '',
            dragged ? styles.dartDragging : '',
            onMoveDart ? styles.dartMovable : '',
          ].join(' ')
          const target = dragged ? segmentAt(pos.x / U, -pos.y / U) : null
          return (
            <g
              key={i}
              className={classes}
              style={{ transform: `translate(${pos.x}px, ${pos.y}px) scale(${1 / view.k})` }}
              onPointerDown={(e) => handlePointerDown(e, i, t)}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              onPointerCancel={() => setDrag(null)}
              onClick={(e) => e.stopPropagation()}
            >
              {/* Größere, unsichtbare Fläche zum Anfassen (Touch). */}
              <circle r={16} className={styles.dartHit} />
              <circle r={7} />
              <text className={styles.dartLabel}>{i + 1}</text>
              {target && (
                <text y={-15} className={styles.dragLabel}>
                  {target.multiplier === 0 ? 'Miss' : target.name}
                </text>
              )}
            </g>
          )
      })}
      </g>
      </g>
      {takeout && <circle r={VIEW - 3} className={styles.takeoutRing} />}
    </svg>
  )
}
