import { useState } from 'react'
import { BoardProblemBadge } from './components/BoardProblemBadge'
import { DartToast } from './components/DartToast'
import { FullscreenButton } from './components/FullscreenButton'
import { DebugBadge } from './components/DebugBadge'
import { DebugOverlay } from './components/DebugOverlay'
import { StatusIndicator } from './components/StatusIndicator'
import { ThemeToggle } from './components/ThemeToggle'
import { useDartDetected } from './hooks/useDartDetected'
import { useWakeLock } from './hooks/useWakeLock'
import { CalibrationPage } from './pages/CalibrationPage'
import { LivePage } from './pages/LivePage'
import { PlayersPage } from './pages/PlayersPage'
import { SettingsPage } from './pages/SettingsPage'
import { TournamentsPage } from './pages/TournamentsPage'

type View = 'live' | 'players' | 'tournaments' | 'settings' | 'calibration'

function App() {
  const [view, setView] = useState<View>('live')
  // Im Live-View liefert useLiveMatch den Toast; die anderen Seiten haben keine Live-Verbindung.
  const lastDart = useDartDetected(view !== 'live')
  useWakeLock() // Monitor soll waehrend des Spiels nicht ausgehen

  let page
  if (view === 'players') {
    page = <PlayersPage onBack={() => setView('live')} />
  } else if (view === 'settings') {
    page = <SettingsPage onBack={() => setView('live')} />
  } else if (view === 'calibration') {
    page = <CalibrationPage onBack={() => setView('live')} />
  } else if (view === 'tournaments') {
    page = <TournamentsPage onBack={() => setView('live')} onMatchStarted={() => setView('live')} />
  } else {
    page = (
      <LivePage
        onNavigatePlayers={() => setView('players')}
        onNavigateTournaments={() => setView('tournaments')}
        onNavigateSettings={() => setView('settings')}
        onNavigateCalibration={() => setView('calibration')}
      />
    )
  }

  return (
    <>
      <ThemeToggle />
      <StatusIndicator />
      <FullscreenButton />
      <DebugBadge />
      <BoardProblemBadge onClick={() => setView('calibration')} />
      <DebugOverlay />
      {lastDart && <DartToast key={lastDart.id} segment={lastDart.segment} />}
      {page}
    </>
  )
}

export default App
