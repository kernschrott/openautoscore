/** Scheibengeometrie, normiert auf den Außenrand des Doubles = 1 (wie `coords`
 * des Boards: x nach rechts, y nach oben). Ringmaße nach dem Standard-Dartboard
 * (170 mm Double-Außenradius). */
export const ORDER = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5] // im Uhrzeigersinn ab oben
export const R_BULL = 0.0374
export const R_OUTER_BULL = 0.0935
export const R_TRIPLE: [number, number] = [0.582, 0.629]
export const R_DOUBLE: [number, number] = [0.953, 1]

export interface BoardHit {
  name: string
  multiplier: number
}

/** Welches Feld liegt unter dem Punkt (x, y) in Board-Koordinaten? Außerhalb
 * des Doubles: Fehlwurf (`0`, wie der Fehlwurf-Button im DartPicker). */
export function segmentAt(x: number, y: number): BoardHit {
  const r = Math.hypot(x, y)
  if (r > R_DOUBLE[1]) return { name: '0', multiplier: 0 }
  if (r <= R_BULL) return { name: 'DB', multiplier: 2 }
  if (r <= R_OUTER_BULL) return { name: 'SB', multiplier: 1 }
  const angle = ((Math.atan2(x, y) * 180) / Math.PI + 360) % 360 // im Uhrzeigersinn ab oben
  const number = ORDER[Math.floor((angle + 9) / 18) % 20]
  if (r >= R_DOUBLE[0]) return { name: `D${number}`, multiplier: 2 }
  if (r >= R_TRIPLE[0] && r <= R_TRIPLE[1]) return { name: `T${number}`, multiplier: 3 }
  return { name: `S${number}`, multiplier: 1 }
}

/** Double-Außenradius in mm (coords 1,0). */
export const BOARD_RADIUS_MM = 170

/** Abstand zur Mitte in mm aus `coords`, null ohne Koordinaten. */
export function distanceMm(coords?: { x: number; y: number } | null): number | null {
  return coords ? Math.hypot(coords.x, coords.y) * BOARD_RADIUS_MM : null
}
