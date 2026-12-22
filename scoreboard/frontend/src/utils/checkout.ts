/** Points of a single dart, e.g. T20 -> 60, DB -> 50, "0" (miss) -> 0 -
 * mirrors backend/game_logic.py `segment_value`. */
export function segmentValue(segment: { name: string; multiplier: number }): number {
  const { name, multiplier } = segment
  if (name === 'SB' || name === 'DB') return 25 * multiplier
  const n = Number(/^[SDT]?(\d+)$/.exec(name)?.[1] ?? 0)
  return n * multiplier
}

export interface CheckoutDart {
  name: string
  multiplier: number
  value: number
}

// Every reachable single-dart value, highest first - among routes of equal
// cost the first one found wins, so higher darts come first (T20 before S20).
const SEGMENTS: CheckoutDart[] = []
for (let n = 20; n >= 1; n--) SEGMENTS.push({ name: `T${n}`, multiplier: 3, value: n * 3 })
SEGMENTS.push({ name: 'DB', multiplier: 2, value: 50 })
for (let n = 20; n >= 1; n--) SEGMENTS.push({ name: `D${n}`, multiplier: 2, value: n * 2 })
SEGMENTS.push({ name: 'SB', multiplier: 1, value: 25 })
for (let n = 20; n >= 1; n--) SEGMENTS.push({ name: `S${n}`, multiplier: 1, value: n })
SEGMENTS.sort((a, b) => b.value - a.value)

// Difficulty of the finishing double - the usual player preference: D20 and
// D16 (halving chain D16-D8-D4-D2), then D10/D12/D18 ..., odd doubles last.
const DOUBLE_COST: Record<number, number> = {
  20: 0, 16: 0.2, 8: 0.4, 10: 0.6, 12: 0.8, 4: 0.9, 18: 1, 6: 1.1, 14: 1.3, 2: 1.5,
}

export type OutRule = 'straight' | 'double' | 'master'

// Letzter Dart bei Straight/Master Out: alle passenden Felder, das
// bequemste gewinnt (Single vor Double vor Triple, Doubles nach Schwierigkeit).
function finishSegment(remaining: number, out: OutRule = 'double'): { seg: CheckoutDart; cost: number } | null {
  if (out !== 'double') {
    let best: { seg: CheckoutDart; cost: number } | null = null
    for (const seg of SEGMENTS) {
      if (seg.value !== remaining || (out === 'master' && seg.multiplier < 2)) continue
      const cost =
        seg.multiplier === 3 ? 1.8 : seg.multiplier === 2 ? (seg.name === 'DB' ? 1.5 : DOUBLE_COST[seg.value / 2] ?? 2) : 0.5
      if (!best || cost < best.cost) best = { seg, cost }
    }
    return best
  }
  if (remaining === 50) return { seg: { name: 'DB', multiplier: 2, value: 50 }, cost: 1.5 }
  if (remaining >= 2 && remaining <= 40 && remaining % 2 === 0) {
    const n = remaining / 2
    return { seg: { name: `D${n}`, multiplier: 2, value: remaining }, cost: DOUBLE_COST[n] ?? 2 }
  }
  return null
}

// Cost of a non-finishing dart: singles are easy (big ones marginally
// preferred), triples get harder the further they are from T20/T19/T18,
// doubles/bull as a setup dart are unattractive.
function setupCost(seg: CheckoutDart): number {
  if (seg.multiplier === 3) return 2 + (20 - seg.value / 3) * 0.3
  if (seg.multiplier === 2) return 3
  if (seg.name === 'SB') return 1.5
  return 1 + (20 - seg.value) * 0.01
}

function findRoute(remaining: number, darts: number, out: OutRule): { route: CheckoutDart[]; cost: number } | null {
  if (darts === 1) {
    const fin = finishSegment(remaining, out)
    return fin ? { route: [fin.seg], cost: fin.cost } : null
  }
  let best: { route: CheckoutDart[]; cost: number } | null = null
  for (const seg of SEGMENTS) {
    if (seg.value >= remaining) continue
    const rest = findRoute(remaining - seg.value, darts - 1, out)
    if (!rest) continue
    const cost = setupCost(seg) + rest.cost
    if (!best || cost < best.cost) best = { route: [seg, ...rest.route], cost }
  }
  return best
}


// Gängige Checkout-Tabelle (Double-out) für 41-170; darunter wird sie in
// `tableRoute` erzeugt. Bogey-Zahlen (159, 162, 163, 165, 166, 168, 169)
// haben bewusst keinen Eintrag - dort gibt es keinen 3-Dart-Weg.
const CHECKOUT_TABLE: Record<number, string> = {
  41: 'S9 D16', 42: 'S10 D16', 43: 'S11 D16', 44: 'S12 D16', 45: 'S13 D16', 46: 'S10 D18', 47: 'S15 D16',
  48: 'S16 D16', 49: 'S17 D16', 50: 'DB', 51: 'S19 D16', 52: 'S20 D16', 53: 'S13 D20', 54: 'S14 D20',
  55: 'S15 D20', 56: 'S16 D20', 57: 'S17 D20', 58: 'S18 D20', 59: 'S19 D20', 60: 'S20 D20', 61: 'T15 D8',
  62: 'T10 D16', 63: 'T13 D12', 64: 'T16 D8', 65: 'T19 D4', 66: 'T10 D18', 67: 'T17 D8', 68: 'T20 D4',
  69: 'T19 D6', 70: 'T10 D20', 71: 'T13 D16', 72: 'T16 D12', 73: 'T19 D8', 74: 'T14 D16', 75: 'T17 D12',
  76: 'T20 D8', 77: 'T19 D10', 78: 'T18 D12', 79: 'T13 D20', 80: 'T20 D10', 81: 'T19 D12', 82: 'DB D16',
  83: 'T17 D16', 84: 'T20 D12', 85: 'T15 D20', 86: 'T18 D16', 87: 'T17 D18', 88: 'T20 D14', 89: 'T19 D16',
  90: 'DB D20', 91: 'T17 D20', 92: 'T20 D16', 93: 'T19 D18', 94: 'T18 D20', 95: 'T19 D19', 96: 'T20 D18',
  97: 'T19 D20', 98: 'T20 D19', 99: 'T19 S10 D16', 100: 'T20 D20', 101: 'T20 S9 D16', 102: 'T20 S10 D16',
  103: 'T19 S10 D18', 104: 'T18 S18 D16', 105: 'T20 S13 D16', 106: 'T20 S10 D18', 107: 'T19 S18 D16',
  108: 'T20 S16 D16', 109: 'T20 S17 D16', 110: 'T20 DB', 111: 'T20 S19 D16', 112: 'T20 T12 D8',
  113: 'T20 S13 D20', 114: 'T20 S14 D20', 115: 'T20 S15 D20', 116: 'T20 S16 D20', 117: 'T20 S17 D20',
  118: 'T20 S18 D20', 119: 'T19 S12 DB', 120: 'T20 S20 D20', 121: 'T20 S11 DB', 122: 'T18 S18 DB',
  123: 'T19 S16 DB', 124: 'T20 S14 DB', 125: 'SB T20 D20', 126: 'T19 S19 DB', 127: 'T20 S17 DB',
  128: 'T18 T14 D16', 129: 'T19 T12 D18', 130: 'T20 S20 DB', 131: 'T20 T13 D16', 132: 'T20 T16 D12',
  133: 'T20 T19 D8', 134: 'T20 T14 D16', 135: 'SB T20 DB', 136: 'T20 T20 D8', 137: 'T20 T19 D10',
  138: 'T20 T18 D12', 139: 'T19 T14 D20', 140: 'T20 T20 D10', 141: 'T20 T19 D12', 142: 'T20 T14 D20',
  143: 'T20 T17 D16', 144: 'T20 T20 D12', 145: 'T20 T15 D20', 146: 'T20 T18 D16', 147: 'T20 T17 D18',
  148: 'T20 T20 D14', 149: 'T20 T19 D16', 150: 'T20 T18 D18', 151: 'T20 T17 D20', 152: 'T20 T20 D16',
  153: 'T20 T19 D18', 154: 'T20 T18 D20', 155: 'T20 T19 D19', 156: 'T20 T20 D18', 157: 'T20 T19 D20',
  158: 'T20 T20 D19', 160: 'T20 T20 D20', 161: 'T20 T17 DB', 164: 'T20 T18 DB', 167: 'T20 T19 DB',
  170: 'T20 T20 DB',
}

function parseSegment(name: string): CheckoutDart {
  if (name === 'DB') return { name, multiplier: 2, value: 50 }
  if (name === 'SB') return { name, multiplier: 1, value: 25 }
  const multiplier = { S: 1, D: 2, T: 3 }[name[0] as 'S' | 'D' | 'T']
  return { name, multiplier, value: Number(name.slice(1)) * multiplier }
}

/** Tabellenweg für `remaining`: 2-40 gerade = direktes Doppel, ungerade =
 * ein Single + Doppel der Halbierungs-Kette (D16/D8/D4/D2); darüber
 * `CHECKOUT_TABLE`. */
function tableRoute(remaining: number): CheckoutDart[] | null {
  if (remaining >= 2 && remaining <= 40) {
    if (remaining % 2 === 0) return [parseSegment(`D${remaining / 2}`)]
    const dbl = remaining <= 3 ? 2 : remaining <= 7 ? 4 : remaining <= 15 ? 8 : remaining <= 31 ? 16 : 32
    return [parseSegment(`S${remaining - dbl}`), parseSegment(`D${dbl / 2}`)]
  }
  const row = CHECKOUT_TABLE[remaining]
  return row ? row.split(' ').map(parseSegment) : null
}

/** Suggested checkout route (default double-out; `out` = Straight/Master) for `remaining` points using at most
 * `maxDarts` darts: the common checkout-chart route if it fits, otherwise the
 * cheapest route found by search (shortest possible first). `null` when no
 * finish exists in that many darts (e.g. a bogey number like 169, or the
 * remaining score is simply too high - 170 is the max 3-dart checkout). */
export function suggestCheckout(remaining: number, maxDarts: number, out: OutRule = 'double'): CheckoutDart[] | null {
  const fromTable = out === 'double' ? tableRoute(remaining) : null
  if (fromTable && fromTable.length <= maxDarts) return fromTable
  for (let darts = 1; darts <= maxDarts; darts++) {
    const found = findRoute(remaining, darts, out)
    if (found) return found.route
  }
  return null
}
