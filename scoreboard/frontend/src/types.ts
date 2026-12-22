export type GameMode = 'x01' | 'cricket'

export const CRICKET_TARGETS = ['20', '19', '18', '17', '16', '15', 'B'] as const
export type CricketTarget = (typeof CRICKET_TARGETS)[number]

export interface Throw {
  segment: { name: string; multiplier: number; bed?: string; number?: number }
  /** Trefferpunkt vom Board, normiert auf den Double-Außenrand = 1 (x nach rechts, y nach oben). Fehlt bei manuell korrigierten Darts. */
  coords?: { x: number; y: number }
  overridden?: boolean
  // Thrown after the checkout dart - shown, but not counted.
  ignored?: boolean
}

export interface ParticipantState {
  player_id: number | null
  name: string
  count_180: number
  average: number
  /** 3-Dart-Schnitt im laufenden Leg (x01). */
  leg_average: number
  mpr: number
  is_on_turn: boolean
}

/** x01 In/Out-Regel: jedes Feld, Double oder Master (Double/Triple). */
export type X01Rule = 'straight' | 'double' | 'master'

export interface SideState {
  side_index: number
  name: string
  participants: ParticipantState[]
  remaining: number | null
  marks: Record<CricketTarget, number> | null
  points: number | null
  /** x01: Seite ist im aktuellen Leg schon "drin" (Double/Master In). */
  opened: boolean
  legs_won: number
  sets_won: number
  bust_pending: boolean
}

export interface ProvisionalWinner {
  side_index: number
  player_id: number | null
  name: string
}

/** Zustand des Board-Dienstes; null = noch unbekannt (Dienst meldet ihn nicht beim Verbinden). */
export type BoardState = 'stopping' | 'stopped' | 'starting' | 'running' | null

export interface MatchState {
  type: 'match_state'
  connected: boolean
  board_state: BoardState
  match_active: boolean
  match_id: number | null
  tournament_match: boolean
  mode: GameMode
  team_mode: boolean
  cricket_targets: CricketTarget[]
  cricket_cutthroat: boolean
  start_score: number
  x01_in: X01Rule
  x01_out: X01Rule
  leg_number: number
  set_number: number
  legs_to_win: number
  sets_to_win: number
  provisional_winner: ProvisionalWinner | null
  current_side_index: number
  current_slot_index: number
  takeout_active: boolean
  current_throws: (Throw | null)[]
  sides: SideState[]
  /** Wurfreihenfolge der Seiten (Seiten-Indizes), nach dem Ausbullen umgeordnet. */
  side_order: number[]
  /** Laufendes Ausbullen vor dem ersten Leg, sonst null. */
  bull_out: BullOutState | null
  /** Undo (#43): "Letzte Aufnahme zurücknehmen" geht gerade (nur im laufenden Leg, laufende Aufnahme leer). */
  can_undo: boolean
  /** Spieler, dessen Aufnahme zurückgenommen würde (für den Tooltip). */
  undo_player: string | null
  /** Eine zurückgenommene Aufnahme wird gerade korrigiert; Board-Darts zählen bis zum Bestätigen nicht. */
  undo_active: boolean
}

export interface BullOutThrower {
  side_index: number
  slot_index: number
  /** Name der Seite (im Team "A1 & A2"). */
  name: string
  /** Wer für die Seite ausbullt (im Team zufällig gewählt). */
  player_name: string
  throw: Throw | null
  /** Abstand zur Mitte in mm; null ohne Koordinaten (dann zählt nur der Ring). */
  distance_mm: number | null
  on_turn: boolean
}

export interface BullOutState {
  round: number
  /** Seiten in Reihenfolge; eine Gruppe mit mehreren Seiten ist ein Gleichstand (noch offen). */
  groups: { side_indices: number[]; resolved: boolean; current: boolean }[]
  /** Werfer der laufenden Runde in Wurfreihenfolge. */
  throwers: BullOutThrower[]
  notice: string | null
}

export interface BullOutRound {
  type: 'bull_out_round'
  round: number
  results: { side_index: number; name: string; segment: Throw['segment']; distance_mm: number | null }[]
  ties: number[][]
}

export interface BullOutCompleted {
  type: 'bull_out_completed'
  order: number[]
  names: string[]
}

export interface VisitCompleted {
  type: 'visit_completed'
  mode: GameMode
  side_index: number
  player_id: number | null
  player_name: string
  side_name: string
  visit_score: number
  darts_thrown: number
  remaining: number | null
  points: number | null
  is_bust: boolean
  is_checkout: boolean
  leg_winner: string | null
}

export interface LegStarted {
  type: 'leg_started'
  leg_number: number
}

export interface LegCompleted {
  type: 'leg_completed'
  match_id: number | null
  leg_number: number
  set_number: number
  winner_side_index: number
  winner_player_id: number | null
  checkout_score: number | null
  cricket_points: number | null
  darts_used: number
}

export interface MatchCompleted {
  type: 'match_completed'
  match_id: number | null
  winner_side_index: number
  winner_player_id: number | null
}

/** Einzelner erkannter Dart, nur gemeldet solange kein Match zaehlt (Detection-Check im Menue). */
export interface DartDetected {
  type: 'dart_detected'
  id: number
  segment: Throw['segment']
}

export type LiveMessage =
  | DartDetected
  | MatchState
  | VisitCompleted
  | LegStarted
  | LegCompleted
  | MatchCompleted
  | BullOutRound
  | BullOutCompleted

export interface Player {
  id: number
  name: string
  active: boolean
  three_dart_avg: number
  legs_played: number
  legs_won: number
  matches_played: number
  matches_won: number
  matches_lost: number
  best_finish: number
  count_180: number
}

export type TournamentFormat = 'knockout' | 'league'

export interface TournamentParticipant {
  player_id: number
  name: string | null
  seed: number
}

export interface TournamentMatchOut {
  id: number
  stage: 'league' | 'bracket' | 'playoff'
  round_number: number
  slot: number
  player1_id: number | null
  player1_name: string | null
  player2_id: number | null
  player2_name: string | null
  match_id: number | null
  winner_id: number | null
  winner_name: string | null
  status: 'pending' | 'ready' | 'in_progress' | 'completed'
}

export interface StandingsRow {
  player_id: number
  name: string | null
  played: number
  wins: number
  losses: number
  legs_for: number
  legs_against: number
  legs_diff: number
}

export interface Tournament {
  id: number
  name: string
  format: TournamentFormat
  status: string
  x01_start_score: number
  x01_in: X01Rule
  x01_out: X01Rule
  legs_to_win: number
  playoff_size: number
  winner_id: number | null
  winner_name: string | null
  created_at: string
  completed_at: string | null
  participants: TournamentParticipant[]
  matches: TournamentMatchOut[]
  standings: StandingsRow[] | null
}

export interface Match {
  id: number
  mode: GameMode
  team_mode: boolean
  side_count: number
  sides: number[][]
  x01_start_score: number
  x01_in: X01Rule
  x01_out: X01Rule
  legs_to_win: number
  sets_to_win: number
  cricket_cutthroat: boolean
  bull_out: boolean
  status: string
  winner_side_index: number | null
  winner_id: number | null
  created_at: string
  completed_at: string | null
}

export interface StatsPlayer {
  player_id: number
  name: string
  side_index: number
  slot_index: number
  darts: number
  visits: number
  three_dart_avg: number
  first9_avg: number
  /** 100-139 Punkte */
  count_100: number
  /** 140-179 Punkte */
  count_140: number
  count_180: number
  busts: number
  best_finish: number
  /** Wenigste Darts in einem gewonnenen Leg (0 = kein Leg gewonnen). */
  best_leg_darts: number
  legs_won: number
  marks_per_round: number
  marks: number
  cricket_points: number
}

export interface StatsVisit {
  player_id: number
  side_index: number
  visit_number: number
  score_before: number | null
  score_after: number | null
  visit_score: number | null
  darts_thrown: number
  is_bust: boolean
  is_checkout: boolean
  marks: number | null
  points: number | null
  throws: Throw[]
}

export interface StatsLeg {
  leg_number: number
  set_number: number
  starting_side_index: number
  winner_side_index: number
  checkout_score: number | null
  cricket_points: number | null
  darts_used: number | null
  visits: StatsVisit[]
}

export interface StatsSide {
  side_index: number
  players: { player_id: number; name: string }[]
}

export interface MatchStats {
  match: Match
  sides: StatsSide[]
  players: StatsPlayer[]
  legs: StatsLeg[]
}
