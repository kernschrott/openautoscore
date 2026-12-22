import styles from './SevenSegment.module.css'

// 7-Segment-Anzeige als SVG (kein Font nötig, skaliert scharf). Höhe = 1em, Farbe = currentColor;
// nicht leuchtende Segmente bleiben schwach sichtbar wie bei echten LED-Anzeigen (--seg-off).
//
//    aaa
//   f   b
//    ggg
//   e   c
//    ddd

type Seg = 'a' | 'b' | 'c' | 'd' | 'e' | 'f' | 'g'
const ALL: Seg[] = ['a', 'b', 'c', 'd', 'e', 'f', 'g']

const GLYPHS: Record<string, string> = {
  '0': 'abcdef',
  '1': 'bc',
  '2': 'abdeg',
  '3': 'abcdg',
  '4': 'bcfg',
  '5': 'acdfg',
  '6': 'acdefg',
  '7': 'abc',
  '8': 'abcdefg',
  '9': 'abcdfg',
  '-': 'g',
  ' ': '',
  // Buchstaben, die auf 7 Segmenten lesbar sind (z.B. "bUSt", "OUt")
  A: 'abcefg',
  b: 'cdefg',
  C: 'adef',
  d: 'bcdeg',
  E: 'adefg',
  F: 'aefg',
  H: 'bcefg',
  L: 'def',
  O: 'abcdef',
  P: 'abefg',
  S: 'acdfg',
  t: 'defg',
  U: 'bcdef',
}

// Zelle 12 x 22, Segmentdicke 2, kleine Fuge zwischen den Segmenten.
const GAP = 0.45
function horizontal(y: number): string {
  const [x1, x2] = [1 + GAP, 11 - GAP]
  return `${x1},${y} ${x1 + 1},${y - 1} ${x2 - 1},${y - 1} ${x2},${y} ${x2 - 1},${y + 1} ${x1 + 1},${y + 1}`
}
function vertical(x: number, y1: number, y2: number): string {
  const [a, b] = [y1 + GAP, y2 - GAP]
  return `${x},${a} ${x + 1},${a + 1} ${x + 1},${b - 1} ${x},${b} ${x - 1},${b - 1} ${x - 1},${a + 1}`
}
const POINTS: Record<Seg, string> = {
  a: horizontal(1),
  g: horizontal(11),
  d: horizontal(21),
  f: vertical(1, 1, 11),
  b: vertical(11, 1, 11),
  e: vertical(1, 11, 21),
  c: vertical(11, 11, 21),
}
const CELL = 14 // Zellbreite inkl. Abstand zur nächsten Ziffer

/** `value` wird rechtsbündig auf `digits` Stellen aufgefüllt (leere Stellen zeigen nur Geister-Segmente). */
export function SevenSegment({
  value,
  digits = 0,
  className,
  label,
}: {
  value: string | number | null | undefined
  digits?: number
  className?: string
  /** Text für Screenreader, Standard: der Wert. */
  label?: string
}) {
  const text = (value == null ? '' : String(value)).padStart(digits, ' ')
  const chars = [...text]
  const width = chars.length * CELL - 2
  return (
    <svg
      className={`${styles.display} ${className ?? ''}`}
      viewBox={`-1 -0.5 ${width + 2} 23`}
      role="img"
      aria-label={label ?? text.trim()}
    >
      {/* leicht kursiv wie echte Anzeigen; Ursprung unten, damit die Ziffern nicht nach links wandern */}
      <g transform="translate(0 22) skewX(-6) translate(0 -22)">
        {chars.map((ch, i) => {
          const on = GLYPHS[ch] ?? GLYPHS[ch.toUpperCase()] ?? ''
          return (
            <g key={i} transform={`translate(${i * CELL} 0)`}>
              {ALL.map((s) => (
                <polygon key={s} points={POINTS[s]} className={on.includes(s) ? styles.on : styles.off} />
              ))}
            </g>
          )
        })}
      </g>
    </svg>
  )
}
