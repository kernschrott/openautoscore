import { useEffect, useState } from 'react'
import { getMatchStats } from '../../api/client'
import type { MatchStats as MatchStatsData } from '../../types'
import { SegmentedControl } from '../SegmentedControl'
import { BreakdownTab } from './BreakdownTab'
import { HeatmapTab } from './HeatmapTab'
import { StatsTab } from './StatsTab'
import { sideName } from './shared'
import styles from './MatchStats.module.css'

type Tab = 'stats' | 'heatmap' | 'breakdown'

const TABS: { value: Tab; label: string }[] = [
  { value: 'stats', label: 'Statistiken' },
  { value: 'heatmap', label: 'Heatmaps' },
  { value: 'breakdown', label: 'Aufschlüsselung' },
]

/** Spielstatistik nach Matchende: Kennzahlen, Heatmaps und Leg-Verlauf. */
export function MatchStats({ matchId, onBack }: { matchId: number; onBack: () => void }) {
  const [stats, setStats] = useState<MatchStatsData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('stats')

  useEffect(() => {
    let cancelled = false
    getMatchStats(matchId)
      .then((s) => !cancelled && setStats(s))
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : 'Statistik konnte nicht geladen werden'))
    return () => {
      cancelled = true
    }
  }, [matchId])

  const winner = stats && stats.match.winner_side_index != null ? sideName(stats, stats.match.winner_side_index) : null

  return (
    <div className={styles.page}>
      <div className={styles.top}>
        <h1 className={styles.title}>Spielstatistik</h1>
        <button type="button" className={styles.back} onClick={onBack}>
          Zurück
        </button>
      </div>

      {error && <p className={styles.error}>{error}</p>}
      {!stats && !error && <p className={styles.empty}>Lade Statistik ...</p>}

      {stats && (
        <>
          {winner && <p className={styles.subtitle}>Sieger: {winner}</p>}
          <SegmentedControl name="Statistik-Ansicht" options={TABS} value={tab} onChange={setTab} />
          <div className={styles.content}>
            {tab === 'stats' && <StatsTab stats={stats} />}
            {tab === 'heatmap' && <HeatmapTab stats={stats} />}
            {tab === 'breakdown' && <BreakdownTab stats={stats} />}
          </div>
        </>
      )}
    </div>
  )
}
