import { useEffect, useState } from 'react'
import { createMatch, listPlayers, startMatch } from '../api/client'
import type { GameMode, Player, X01Rule } from '../types'
import { SegmentedControl } from './SegmentedControl'
import { X01RuleSelect } from './X01RuleSelect'
import styles from './MatchSetup.module.css'

type Step = 'mode' | 'setup' | 'order'
type Layout = 'ffa' | 'team'

const MODE_OPTIONS = [
  { value: 'x01' as const, label: 'X01', sublabel: 'Von einem Start-Score exakt auf null herunterspielen', tag: { text: 'X01', color: 'success' as const } },
  { value: 'cricket' as const, label: 'Cricket', sublabel: 'Zielzahlen 15-20 & Bull schließen und dabei Punkte sichern', tag: { text: 'Cricket', color: 'info' as const } },
]

function PlayerRow({
  players,
  value,
  onChange,
  label,
  usedElsewhere,
}: {
  players: Player[]
  value: number | ''
  onChange: (id: number | '') => void
  label: string
  usedElsewhere: Set<number>
}) {
  return (
    <div className={styles.playerRow}>
      <span className={styles.playerRowLabel}>{label}</span>
      <select
        className={styles.playerRowSelect}
        value={value}
        onChange={(e) => onChange(e.target.value ? Number(e.target.value) : '')}
      >
        <option value="">Auswählen …</option>
        {players.map((p) => (
          <option key={p.id} value={p.id} disabled={usedElsewhere.has(p.id) && p.id !== value}>
            {p.name}
          </option>
        ))}
      </select>
    </div>
  )
}

export function MatchSetup({ onBack }: { onBack: () => void }) {
  const [players, setPlayers] = useState<Player[]>([])
  const [step, setStep] = useState<Step>('mode')
  const [mode, setMode] = useState<GameMode>('x01')
  const [layout, setLayout] = useState<Layout>('ffa')
  const [playerCount, setPlayerCount] = useState<1 | 2 | 3 | 4>(2)
  const [ffaIds, setFfaIds] = useState<(number | '')[]>(['', ''])
  const [teamAIds, setTeamAIds] = useState<(number | '')[]>(['', ''])
  const [teamBIds, setTeamBIds] = useState<(number | '')[]>(['', ''])
  const [startScore, setStartScore] = useState(501)
  const [x01In, setX01In] = useState<X01Rule>('straight')
  const [x01Out, setX01Out] = useState<X01Rule>('double')
  const [legsToWin, setLegsToWin] = useState(1)
  const [cutthroat, setCutthroat] = useState(false)
  const [bullOut, setBullOut] = useState(true)
  // Von Hand festgelegte Reihenfolge (4 Spieler), Spieler-IDs von Platz 1 an.
  const [orderIds, setOrderIds] = useState<number[]>([])
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    listPlayers()
      .then(setPlayers)
      .catch((e) => setError(e instanceof Error ? e.message : 'Laden fehlgeschlagen'))
  }, [])

  function changePlayerCount(n: 1 | 2 | 3 | 4) {
    setPlayerCount(n)
    setFfaIds((prev) => {
      const next = prev.slice(0, n)
      while (next.length < n) next.push('')
      return next
    })
  }

  function setFfaId(index: number, id: number | '') {
    setFfaIds((prev) => prev.map((v, i) => (i === index ? id : v)))
  }

  const allSelected = layout === 'ffa' ? ffaIds : [...teamAIds, ...teamBIds]
  const chosenIds = allSelected.filter((v): v is number => v !== '')
  const usedElsewhere = new Set(chosenIds)
  const allFilled = allSelected.every((v) => v !== '')
  const allDistinct = new Set(chosenIds).size === chosenIds.length
  const canStart = allFilled && allDistinct && !starting
  // Training (eine Seite) bullt nie aus. Bei 4 Seiten passt das Ausbullen nicht in eine
  // Board-Aufnahme (Takeout nach 3 Darts): die Reihenfolge wird dann hier von Hand festgelegt.
  const training = layout === 'ffa' && playerCount === 1
  const manualOrder = bullOut && layout === 'ffa' && playerCount === 4

  function handleStart() {
    if (!canStart) return
    if (manualOrder) {
      setOrderIds([])
      setError(null)
      setStep('order')
      return
    }
    const sides =
      layout === 'ffa'
        ? (ffaIds as number[]).map((id) => ({ player_ids: [id] }))
        : [{ player_ids: teamAIds as number[] }, { player_ids: teamBIds as number[] }]
    void createAndStart(sides, bullOut && !training)
  }

  /** Platz vergeben; ist nur noch einer offen, bekommt er den letzten Platz. */
  function pickOrder(id: number) {
    setOrderIds((prev) => {
      const next = [...prev, id]
      const rest = (ffaIds as number[]).filter((p) => !next.includes(p))
      return rest.length === 1 ? [...next, rest[0]] : next
    })
  }

  async function createAndStart(sides: { player_ids: number[] }[], withBullOut: boolean) {
    setStarting(true)
    setError(null)
    try {
      const match = await createMatch({
        mode,
        sides,
        x01_start_score: mode === 'x01' ? startScore : undefined,
        x01_in: mode === 'x01' ? x01In : undefined,
        x01_out: mode === 'x01' ? x01Out : undefined,
        legs_to_win: legsToWin,
        sets_to_win: 1,
        cricket_cutthroat: mode === 'cricket' ? cutthroat : undefined,
        bull_out: withBullOut,
      })
      await startMatch(match.id)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Match konnte nicht gestartet werden')
      setStarting(false)
    }
  }

  if (step === 'mode') {
    return (
      <div className={styles.page}>
        <div className={styles.headerRow}>
          <button className={styles.backBtn} onClick={onBack}>
            ← Zurück
          </button>
        </div>
        <p className={styles.title}>Spielmodus wählen</p>
        <SegmentedControl
          name="Spielmodus"
          variant="cards"
          options={MODE_OPTIONS}
          value={mode}
          onChange={(v) => {
            setMode(v)
            setStep('setup')
          }}
        />
      </div>
    )
  }

  if (step === 'order') {
    const nameOf = (id: number) => players.find((p) => p.id === id)?.name ?? '?'
    const open = (ffaIds as number[]).filter((id) => !orderIds.includes(id))
    const done = open.length === 0
    return (
      <div className={styles.page}>
        <div className={styles.headerRow}>
          <button className={styles.backBtn} onClick={() => setStep('setup')}>
            ← Zurück
          </button>
        </div>
        <p className={styles.title}>Ausbullen — Reihenfolge</p>
        <p className={styles.hint}>
          Alle werfen einen Dart aufs Bull. Dann der Reihe nach antippen, wer am nächsten an der Mitte ist.
        </p>

        <ol className={styles.orderSlots}>
          {[0, 1, 2, 3].map((i) => {
            const id = orderIds[i]
            return (
              <li
                key={i}
                className={`${styles.orderSlot} ${id == null ? styles.orderSlotEmpty : ''} ${i === orderIds.length ? styles.orderSlotNext : ''}`}
              >
                <span className={styles.orderNum}>{i + 1}.</span>
                <span className={styles.orderName}>{id != null ? nameOf(id) : '…'}</span>
              </li>
            )
          })}
        </ol>

        {!done && (
          <div className={styles.section}>
            <p className={styles.orderPrompt}>Wer ist auf Platz {orderIds.length + 1}?</p>
            <div className={styles.pickGrid}>
              {open.map((id) => (
                <button key={id} className={styles.pickBtn} onClick={() => pickOrder(id)}>
                  {nameOf(id)}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className={styles.section}>
          <button className={styles.resetOrderBtn} onClick={() => setOrderIds([])} disabled={orderIds.length === 0}>
            Neu festlegen
          </button>
        </div>

        {error && <p className={styles.error}>{error}</p>}

        <button
          className={styles.startBtn}
          onClick={() => createAndStart(orderIds.map((id) => ({ player_ids: [id] })), false)}
          disabled={!done || starting}
        >
          {starting ? 'Starte …' : 'Match starten'}
        </button>
      </div>
    )
  }

  return (
    <div className={styles.page}>
      <div className={styles.headerRow}>
        <button className={styles.backBtn} onClick={() => setStep('mode')}>
          ← Zurück
        </button>
      </div>
      <p className={styles.title}>{mode === 'x01' ? 'X01' : 'Cricket'} — Spieler & Optionen</p>

      {players.length < 1 ? (
        <p className={styles.hint}>Erst unter "Spieler" mindestens einen Spieler anlegen.</p>
      ) : (
        <>
          <div className={styles.section}>
            <SegmentedControl
              name="Modus"
              options={[
                { value: 'ffa', label: 'Einzeln' },
                { value: 'team', label: 'Team (2v2)' },
              ]}
              value={layout}
              onChange={setLayout}
            />
          </div>

          {layout === 'ffa' && (
            <div className={styles.section}>
              <SegmentedControl
                name="Spieleranzahl"
                options={[
                  { value: '1', label: 'Training' },
                  { value: '2', label: '2 Spieler' },
                  { value: '3', label: '3 Spieler' },
                  { value: '4', label: '4 Spieler' },
                ]}
                value={String(playerCount)}
                onChange={(v) => changePlayerCount(Number(v) as 1 | 2 | 3 | 4)}
              />
            </div>
          )}

          <div className={styles.section}>
            {layout === 'ffa' ? (
              <div className={styles.playerList}>
                {ffaIds.map((id, i) => (
                  <PlayerRow
                    key={i}
                    players={players}
                    value={id}
                    onChange={(v) => setFfaId(i, v)}
                    label={playerCount === 1 ? 'Spieler' : `Spieler ${i + 1}`}
                    usedElsewhere={usedElsewhere}
                  />
                ))}
              </div>
            ) : (
              <div className={styles.teamColumns}>
                <div className={styles.teamColumn}>
                  <p className={styles.teamLabel}>Team A</p>
                  <div className={styles.playerList}>
                    <PlayerRow
                      players={players}
                      value={teamAIds[0]}
                      onChange={(v) => setTeamAIds([v, teamAIds[1]])}
                      label="A1"
                      usedElsewhere={usedElsewhere}
                    />
                    <PlayerRow
                      players={players}
                      value={teamAIds[1]}
                      onChange={(v) => setTeamAIds([teamAIds[0], v])}
                      label="A2"
                      usedElsewhere={usedElsewhere}
                    />
                  </div>
                </div>
                <div className={styles.teamColumn}>
                  <p className={styles.teamLabel}>Team B</p>
                  <div className={styles.playerList}>
                    <PlayerRow
                      players={players}
                      value={teamBIds[0]}
                      onChange={(v) => setTeamBIds([v, teamBIds[1]])}
                      label="B1"
                      usedElsewhere={usedElsewhere}
                    />
                    <PlayerRow
                      players={players}
                      value={teamBIds[1]}
                      onChange={(v) => setTeamBIds([teamBIds[0], v])}
                      label="B2"
                      usedElsewhere={usedElsewhere}
                    />
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className={`${styles.optionsGrid} ${mode !== 'cricket' ? styles.optionsGridSingle : ''}`}>
            <div className={styles.optionsCard}>
              <p className={styles.optionsTitle}>Spiel-Optionen</p>
              {mode === 'x01' && (
                <div className={styles.numberRow}>
                  <label>Start-Score</label>
                  <input
                    type="number"
                    value={startScore}
                    onChange={(e) => setStartScore(Number(e.target.value))}
                    min={2}
                    step={1}
                  />
                </div>
              )}
              {mode === 'x01' && (
                <X01RuleSelect x01In={x01In} x01Out={x01Out} onChangeIn={setX01In} onChangeOut={setX01Out} />
              )}
              <div className={styles.numberRow}>
                <label>Siegs-Legs</label>
                <input
                  type="number"
                  value={legsToWin}
                  onChange={(e) => setLegsToWin(Number(e.target.value))}
                  min={1}
                  step={1}
                />
              </div>
              {!training && (
                <label className={styles.checkboxRow}>
                  <input type="checkbox" checked={bullOut} onChange={(e) => setBullOut(e.target.checked)} />
                  {layout === 'ffa' && playerCount === 4
                    ? 'Ausbullen (bei 4 Spielern Reihenfolge danach von Hand festlegen)'
                    : 'Ausbullen (wer näher an der Mitte ist, beginnt)'}
                </label>
              )}
            </div>

            {mode === 'cricket' && (
              <div className={styles.optionsCard}>
                <p className={styles.optionsTitle}>Zusätzliche Optionen</p>
                <label className={styles.checkboxRow}>
                  <input type="checkbox" checked={cutthroat} onChange={(e) => setCutthroat(e.target.checked)} />
                  Cut-Throat (Punkte gehen an die Gegner, wenigste gewinnt)
                </label>
              </div>
            )}
          </div>

          {error && <p className={styles.error}>{error}</p>}

          <button className={styles.startBtn} onClick={handleStart} disabled={!canStart}>
            {starting ? 'Starte …' : manualOrder ? 'Weiter zum Ausbullen' : 'Match starten'}
          </button>
        </>
      )}
    </div>
  )
}
