import { useEffect, useState } from 'react'
import {
  abortTournament,
  createTournament,
  createTournamentMatch,
  getTournament,
  listPlayers,
  listTournaments,
  startMatch,
} from '../api/client'
import { SegmentedControl } from '../components/SegmentedControl'
import { X01RuleSelect } from '../components/X01RuleSelect'
import type { Player, Tournament, TournamentFormat, TournamentMatchOut, X01Rule } from '../types'
import styles from './TournamentsPage.module.css'

type View = 'list' | 'create' | 'detail'

function roundLabel(stage: TournamentMatchOut['stage'], roundNumber: number, roundsInStage: number): string {
  if (stage === 'league') return `Spieltag ${roundNumber}`
  const fromEnd = roundsInStage - roundNumber
  if (fromEnd === 0) return 'Finale'
  if (fromEnd === 1) return 'Halbfinale'
  if (fromEnd === 2) return 'Viertelfinale'
  return `Runde ${roundNumber}`
}

function MatchRow({
  tm,
  onStart,
  starting,
}: {
  tm: TournamentMatchOut
  onStart: (tm: TournamentMatchOut) => void
  starting: boolean
}) {
  const isBye = tm.status === 'completed' && (tm.player1_id === null || tm.player2_id === null)
  return (
    <div className={styles.matchRow}>
      <span className={`${styles.matchPlayer} ${tm.winner_id != null && tm.winner_id === tm.player1_id ? styles.winner : ''}`}>
        {tm.player1_name ?? (isBye ? 'Freilos' : 'TBD')}
      </span>
      <span className={styles.matchVs}>vs</span>
      <span className={`${styles.matchPlayer} ${tm.winner_id != null && tm.winner_id === tm.player2_id ? styles.winner : ''}`}>
        {tm.player2_name ?? (isBye ? 'Freilos' : 'TBD')}
      </span>
      {tm.status === 'ready' && (
        <button className={styles.startMatchBtn} onClick={() => onStart(tm)} disabled={starting}>
          {starting ? 'Starte …' : 'Start'}
        </button>
      )}
      {tm.status === 'completed' && <span className={styles.doneTag}>Fertig</span>}
      {tm.status === 'pending' && <span className={styles.pendingTag}>Wartet</span>}
    </div>
  )
}

export function TournamentsPage({ onBack, onMatchStarted }: { onBack: () => void; onMatchStarted: () => void }) {
  const [view, setView] = useState<View>('list')
  const [tournaments, setTournaments] = useState<Tournament[]>([])
  const [players, setPlayers] = useState<Player[]>([])
  const [selected, setSelected] = useState<Tournament | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState<number | null>(null)

  const [name, setName] = useState('')
  const [format, setFormat] = useState<TournamentFormat>('knockout')
  const [selectedPlayerIds, setSelectedPlayerIds] = useState<Set<number>>(new Set())
  const [startScore, setStartScore] = useState(501)
  const [x01In, setX01In] = useState<X01Rule>('straight')
  const [x01Out, setX01Out] = useState<X01Rule>('double')
  const [legsToWin, setLegsToWin] = useState(1)
  const [playoffSize, setPlayoffSize] = useState(4)
  const [creating, setCreating] = useState(false)

  async function refreshList() {
    try {
      setTournaments(await listTournaments())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Laden fehlgeschlagen')
    }
  }

  useEffect(() => {
    refreshList()
  }, [])

  async function openCreate() {
    setError(null)
    try {
      setPlayers(await listPlayers())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Laden fehlgeschlagen')
    }
    setView('create')
  }

  async function openDetail(id: number) {
    setError(null)
    try {
      setSelected(await getTournament(id))
      setView('detail')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Laden fehlgeschlagen')
    }
  }

  function togglePlayer(id: number) {
    setSelectedPlayerIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const canCreate = name.trim().length > 0 && selectedPlayerIds.size >= 3 && !creating

  async function handleCreate() {
    if (!canCreate) return
    setCreating(true)
    setError(null)
    try {
      const tournament = await createTournament({
        name: name.trim(),
        format,
        player_ids: [...selectedPlayerIds],
        x01_start_score: startScore,
        x01_in: x01In,
        x01_out: x01Out,
        legs_to_win: legsToWin,
        playoff_size: format === 'league' ? playoffSize : undefined,
      })
      setSelected(tournament)
      setView('detail')
      setName('')
      setSelectedPlayerIds(new Set())
      await refreshList()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Turnier konnte nicht erstellt werden')
    } finally {
      setCreating(false)
    }
  }

  async function handleStartMatch(tm: TournamentMatchOut) {
    if (!selected) return
    setStarting(tm.id)
    setError(null)
    try {
      const { match_id } = await createTournamentMatch(selected.id, tm.id)
      await startMatch(match_id)
      onMatchStarted()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Match konnte nicht gestartet werden')
      setStarting(null)
    }
  }

  async function handleAbort() {
    if (!selected) return
    if (!confirm('Turnier wirklich abbrechen?')) return
    try {
      await abortTournament(selected.id)
      await refreshList()
      setView('list')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Abbrechen fehlgeschlagen')
    }
  }

  if (view === 'create') {
    return (
      <div className={styles.page}>
        <button className={styles.backBtn} onClick={() => setView('list')}>
          ← Zurück
        </button>
        <p className={styles.title}>Neues Turnier</p>

        <div className={styles.section}>
          <input
            className={styles.nameInput}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Turniername"
          />
        </div>

        <div className={styles.section}>
          <SegmentedControl
            name="Format"
            options={[
              { value: 'knockout', label: 'Turnierbaum (KO)' },
              { value: 'league', label: 'Liga mit Endspielen' },
            ]}
            value={format}
            onChange={setFormat}
          />
        </div>

        <div className={styles.section}>
          <p className={styles.sectionLabel}>Teilnehmer (mind. 3)</p>
          <div className={styles.playerGrid}>
            {players.map((p) => (
              <label key={p.id} className={styles.playerCheck}>
                <input
                  type="checkbox"
                  checked={selectedPlayerIds.has(p.id)}
                  onChange={() => togglePlayer(p.id)}
                />
                {p.name}
              </label>
            ))}
          </div>
          {players.length < 3 && <p className={styles.hint}>Erst unter "Spieler" mindestens 3 Spieler anlegen.</p>}
        </div>

        <div className={styles.optionsGrid}>
          <div className={styles.optionsCard}>
            <p className={styles.optionsTitle}>Match-Optionen</p>
            <div className={styles.numberRow}>
              <label>Start-Score</label>
              <input type="number" value={startScore} onChange={(e) => setStartScore(Number(e.target.value))} min={2} />
            </div>
            <X01RuleSelect x01In={x01In} x01Out={x01Out} onChangeIn={setX01In} onChangeOut={setX01Out} />
            <div className={styles.numberRow}>
              <label>Siegs-Legs</label>
              <input type="number" value={legsToWin} onChange={(e) => setLegsToWin(Number(e.target.value))} min={1} />
            </div>
          </div>
          {format === 'league' && (
            <div className={styles.optionsCard}>
              <p className={styles.optionsTitle}>Playoff</p>
              <div className={styles.numberRow}>
                <label>Teilnehmer im Playoff</label>
                <input type="number" value={playoffSize} onChange={(e) => setPlayoffSize(Number(e.target.value))} min={2} />
              </div>
            </div>
          )}
        </div>

        {error && <p className={styles.error}>{error}</p>}

        <button className={styles.startBtn} onClick={handleCreate} disabled={!canCreate}>
          {creating ? 'Erstelle …' : 'Turnier erstellen'}
        </button>
      </div>
    )
  }

  if (view === 'detail' && selected) {
    const stages = [...new Set(selected.matches.map((m) => m.stage))]
    return (
      <div className={styles.page}>
        <button className={styles.backBtn} onClick={() => setView('list')}>
          ← Zurück
        </button>
        <p className={styles.title}>{selected.name}</p>
        <p className={styles.subtitle}>
          {selected.format === 'knockout' ? 'Turnierbaum' : 'Liga mit Endspielen'} · {selected.status}
        </p>

        {selected.winner_name && (
          <div className={styles.winnerBanner}>🏆 {selected.winner_name} gewinnt das Turnier!</div>
        )}

        {selected.standings && (
          <div className={styles.section}>
            <p className={styles.sectionLabel}>Tabelle</p>
            <table className={styles.standingsTable}>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Spieler</th>
                  <th>Sp</th>
                  <th>S/N</th>
                  <th>Legs</th>
                  <th>Diff</th>
                </tr>
              </thead>
              <tbody>
                {selected.standings.map((row, i) => (
                  <tr key={row.player_id}>
                    <td>{i + 1}</td>
                    <td>{row.name}</td>
                    <td>{row.played}</td>
                    <td>
                      {row.wins}/{row.losses}
                    </td>
                    <td>
                      {row.legs_for}:{row.legs_against}
                    </td>
                    <td>{row.legs_diff}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {stages.map((stage) => {
          const stageMatches = selected.matches.filter((m) => m.stage === stage)
          const rounds = [...new Set(stageMatches.map((m) => m.round_number))].sort((a, b) => a - b)
          return (
            <div key={stage} className={styles.section}>
              <p className={styles.sectionLabel}>
                {stage === 'league' ? 'Liga-Phase' : stage === 'playoff' ? 'Playoff' : 'Turnierbaum'}
              </p>
              {rounds.map((r) => (
                <div key={r} className={styles.roundBlock}>
                  <p className={styles.roundLabel}>{roundLabel(stage, r, rounds.length)}</p>
                  {stageMatches
                    .filter((m) => m.round_number === r)
                    .map((tm) => (
                      <MatchRow key={tm.id} tm={tm} onStart={handleStartMatch} starting={starting === tm.id} />
                    ))}
                </div>
              ))}
            </div>
          )
        })}

        {error && <p className={styles.error}>{error}</p>}

        {selected.status !== 'completed' && selected.status !== 'aborted' && (
          <button className={styles.abortBtn} onClick={handleAbort}>
            Turnier abbrechen
          </button>
        )}
      </div>
    )
  }

  return (
    <div className={styles.page}>
      <button className={styles.backBtn} onClick={onBack}>
        ← Zurück
      </button>
      <p className={styles.title}>Turniere</p>

      <button className={styles.startBtn} onClick={openCreate}>
        Neues Turnier
      </button>

      {error && <p className={styles.error}>{error}</p>}

      {tournaments.length === 0 ? (
        <p className={styles.hint}>Noch keine Turniere angelegt.</p>
      ) : (
        <div className={styles.list}>
          {tournaments.map((t) => (
            <button key={t.id} className={styles.tournamentRow} onClick={() => openDetail(t.id)}>
              <span className={styles.tournamentName}>{t.name}</span>
              <span className={styles.tournamentMeta}>
                {t.format === 'knockout' ? 'KO' : 'Liga'} · {t.status}
                {t.winner_name ? ` · Sieger: ${t.winner_name}` : ''}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
