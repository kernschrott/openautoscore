import type { MatchStats, StatsLeg, StatsVisit } from '../../types'

/** Linien-/Punktfarbe einer Seite (Tokens `--series-1..4`, zyklisch wie die Seiten-Gradients). */
export function sideColor(sideIndex: number): string {
  return `var(--series-${(sideIndex % 4) + 1})`
}

export function sideGradient(sideIndex: number): string {
  return `var(--side-gradient-${(sideIndex % 4) + 1})`
}

export function sideName(stats: MatchStats, sideIndex: number): string {
  const side = stats.sides[sideIndex]
  return side ? side.players.map((p) => p.name).join(' & ') : `Seite ${sideIndex + 1}`
}

export function legLabel(stats: MatchStats, leg: StatsLeg): string {
  return stats.match.sets_to_win > 1 ? `Satz ${leg.set_number} · Leg ${leg.leg_number}` : `Leg ${leg.leg_number}`
}

/** Aufnahmen einer Seite im Leg, in Wurfreihenfolge (Runde k = k-te Aufnahme der Seite). */
export function sideVisits(leg: StatsLeg, sideIndex: number): StatsVisit[] {
  return leg.visits.filter((v) => v.side_index === sideIndex).sort((a, b) => a.visit_number - b.visit_number)
}
