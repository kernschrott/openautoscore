import type { MatchState, Match, MatchStats, Player, Tournament, TournamentFormat, X01Rule } from '../types'

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
    ...init,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail ?? body.error ?? `Anfrage fehlgeschlagen (${res.status})`)
  }
  if (res.status === 204) return undefined as T
  return res.json()
}

export function getLiveState(signal?: AbortSignal): Promise<MatchState> {
  return request('/api/live/current', { signal })
}

export async function correctThrow(
  index: number,
  name: string,
  multiplier: number,
  coords?: { x: number; y: number },
): Promise<void> {
  await request('/api/live/correct-throw', {
    method: 'POST',
    body: JSON.stringify({ index, name, multiplier, coords }),
  })
}

export async function commitTakeout(): Promise<void> {
  await request('/api/live/commit-takeout', { method: 'POST' })
}

/** Letzte Aufnahme zurücknehmen (#43): vorheriger Spieler wieder dran, Darts korrigierbar. */
export async function undoVisit(): Promise<void> {
  await request('/api/live/undo-visit', { method: 'POST' })
}

export async function resetBoard(): Promise<void> {
  await request('/api/live/reset-board', { method: 'POST' })
}

export function getMatchStats(matchId: number): Promise<MatchStats> {
  return request(`/api/matches/${matchId}/stats`)
}

export function listPlayers(): Promise<Player[]> {
  return request('/api/players?active=true')
}

export function createPlayer(name: string): Promise<Player> {
  return request('/api/players', { method: 'POST', body: JSON.stringify({ name }) })
}

export function updatePlayer(id: number, name: string): Promise<Player> {
  return request(`/api/players/${id}`, { method: 'PUT', body: JSON.stringify({ name }) })
}

export function deletePlayer(id: number): Promise<void> {
  return request(`/api/players/${id}`, { method: 'DELETE' })
}

export function createMatch(body: {
  mode: 'x01' | 'cricket'
  sides: { player_ids: number[] }[]
  x01_start_score?: number
  x01_in?: X01Rule
  x01_out?: X01Rule
  legs_to_win?: number
  sets_to_win?: number
  cricket_cutthroat?: boolean
  bull_out?: boolean
}): Promise<Match> {
  return request('/api/matches', { method: 'POST', body: JSON.stringify(body) })
}

export function startMatch(id: number): Promise<void> {
  return request(`/api/matches/${id}/start`, { method: 'POST' })
}

export function abortMatch(id: number): Promise<void> {
  return request(`/api/matches/${id}/abort`, { method: 'POST' })
}

export function listTournaments(): Promise<Tournament[]> {
  return request('/api/tournaments')
}

export function getTournament(id: number): Promise<Tournament> {
  return request(`/api/tournaments/${id}`)
}

export function createTournament(body: {
  name: string
  format: TournamentFormat
  player_ids: number[]
  x01_start_score: number
  x01_in?: X01Rule
  x01_out?: X01Rule
  legs_to_win: number
  playoff_size?: number
}): Promise<Tournament> {
  return request('/api/tournaments', { method: 'POST', body: JSON.stringify(body) })
}

export function createTournamentMatch(tournamentId: number, tournamentMatchId: number): Promise<{ match_id: number }> {
  return request(`/api/tournaments/${tournamentId}/matches/${tournamentMatchId}/create-match`, { method: 'POST' })
}

export function abortTournament(id: number): Promise<Tournament> {
  return request(`/api/tournaments/${id}/abort`, { method: 'POST' })
}
