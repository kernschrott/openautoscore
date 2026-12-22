import { segmentValue } from './checkout'

export type AchievementTier = 'legendary' | 'epic' | 'high' | 'ton' | 'fun' | 'stamp'

export interface Achievement {
  kind: string
  title: string
  caption: string
  tier: AchievementTier
  /** Entsteht durch ein Checkout - wird bei Matchende an der Gewinner-Feier gezeigt. */
  checkout: boolean
  score: number
}

type Seg = { name: string; multiplier: number }

const number = (name: string) => Number(/^[SDT]?(\d+)$/.exec(name)?.[1] ?? 0)
const isBull = (name: string) => name === 'SB' || name === 'DB'

function make(kind: string, title: string, caption: string, tier: AchievementTier, checkout: boolean, score: number): Achievement {
  return { kind, title, caption, tier, checkout, score }
}

/** Erkennt den Erfolg für den laufenden Besuch (nur X01, keine Busts).
 * `segments`: die gezählten Darts des Besuchs (ohne die nach dem Checkout),
 * `checkout`: Besuch beendet gerade das Leg, `legDarts`: Darts des Legs
 * inklusive dieses Besuchs. Pro Besuch wird nur der höchstpriorisierte
 * Erfolg geliefert. Nicht erkennbar (das Board liefert nur Segmente):
 * "Robin Hood". Bust hat schon seinen eigenen Stempel im Scoreboard. */
export function detectAchievement(input: {
  segments: Seg[]
  checkout: boolean
  startScore: number
  legDarts: number
}): Achievement | null {
  const { segments, checkout, startScore, legDarts } = input
  const n = segments.length
  if (n === 0) return null
  const score = segments.reduce((sum, s) => sum + segmentValue(s), 0)
  const last = segments[n - 1]
  const names = segments.map((s) => s.name)

  if (checkout) {
    if (startScore === 501 && legDarts === 9) {
      return make('nine-darter', '9 DARTS!', '9-DARTER · PERFEKTES LEG', 'legendary', true, score)
    }
    if (score === 170) return make('big-fish', '170', 'THE BIG FISH', 'legendary', true, score)
    if (n === 3 && names.every((nm) => number(nm) === number(names[0]) && number(nm) > 0)) {
      const mults = new Set(segments.map((s) => s.multiplier))
      if (mults.size === 3) return make('shanghai', 'SHANGHAI', `${names.join(' · ')} · CHECKOUT`, 'epic', true, score)
    }
    if (score >= 100 && score <= 169) return make('high-finish', `${score}`, 'HIGH FINISH', 'epic', true, score)
    if (last.name === 'D1') return make('mad-house', 'MAD HOUSE', 'CHECKOUT ÜBER DOUBLE 1', 'epic', true, score)
    if (last.name === 'DB') return make('bullseye-finish', 'BULLSEYE FINISH', 'CHECKOUT ÜBER DAS BULL', 'epic', true, score)
    if (startScore >= 501 && legDarts < 15) {
      return make('short-leg', 'SHORT LEG', `LEG IN ${legDarts} DARTS`, 'high', true, score)
    }
  }

  if (n !== 3) return null

  if (score === 180) return make('ton-80', '180!', 'TON 80', 'legendary', false, score)
  if (names.every(isBull)) return make('hat-trick', 'HAT TRICK', '3× BULL', 'epic', false, score)
  if (new Set(names).size === 3 && segments.every((s) => s.multiplier === 3)) {
    return make('white-horse', 'WHITE HORSE', names.join(' · '), 'epic', false, score)
  }
  if (names.every((nm) => nm === names[0]) && segments[0].multiplier > 0) {
    const consistent = segments[0].multiplier === 1 ? ' · CONSISTENT' : ''
    return make('three-in-a-bed', 'THREE IN A BED', `3× ${names[0]}${consistent}`, 'epic', false, score)
  }
  if (score >= 140) return make('high-ton', `${score}`, 'HIGH TON', 'high', false, score)
  if (score >= 100) return make('low-ton', `${score}`, 'LOW TON', 'ton', false, score)
  if (score === 66) return make('devil', '66', 'DEVIL', 'fun', false, score)
  if (score === 57) return make('heinz', '57', 'HEINZ', 'fun', false, score)
  if (score === 26) return make('fish-and-chips', '26', 'FISH & CHIPS', 'fun', false, score)
  if (score === 0) return make('no-score', 'NO SCORE', '3 DARTS DANEBEN', 'stamp', false, score)
  return null
}
