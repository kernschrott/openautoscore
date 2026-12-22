// Theme-Register: je Theme Name, Beschreibung und optional eigene Layouts für Slots des Live-Bilds.
// Fehlt ein Slot, gilt das Standard-Layout. Farben, Schriften, Effekte: Tokens in index.css (dark/light)
// bzw. themes/<id>/tokens.css, gesetzt über data-theme am <html> (hooks/useTheme.ts).
//
// Neues Theme: 1. Id in THEME_IDS (hooks/useTheme.ts) und im Inline-Script von index.html,
// 2. themes/<id>/tokens.css mit :root[data-theme='<id>'] { ... }, hier importieren,
// 3. Eintrag in THEMES, 4. optional eigenes Layout (useScoreboardModel + components/scoreboard/parts.tsx).
import type { ComponentType } from 'react'
import { Scoreboard, type ScoreboardProps } from '../components/Scoreboard'
import { useTheme, type ThemeId } from '../hooks/useTheme'
import { CyberScoreboard } from './cyberpunk/CyberScoreboard'
import { RetroScoreboard } from './retro/RetroScoreboard'
import './retro/tokens.css'
import './cyberpunk/tokens.css'

export interface ThemeDef {
  id: ThemeId
  label: string
  description: string
  layouts: {
    /** Live-Scoreboard (Spielstand, Scheibe, Darts). */
    scoreboard?: ComponentType<ScoreboardProps>
  }
}

export const THEMES: ThemeDef[] = [
  { id: 'dark', label: 'Standard dunkel', description: 'Karten mit Farbverlauf je Spieler', layouts: {} },
  { id: 'light', label: 'Standard hell', description: 'Wie Standard, für helle Räume', layouts: {} },
  {
    id: 'retro',
    label: 'Retro',
    description: 'LED-Anzeigetafel: 7-Segment-Ziffern, Amber auf Schwarz',
    layouts: { scoreboard: RetroScoreboard },
  },
  {
    id: 'cyberpunk',
    label: 'Cyberpunk',
    description: 'Neon, schräge Panels, Scanlines, Glitch bei Bust',
    layouts: { scoreboard: CyberScoreboard },
  },
]

/** Scoreboard-Layout des aktiven Themes (Standard, wenn das Theme keins mitbringt). */
export function useScoreboardLayout(): ComponentType<ScoreboardProps> {
  const theme = useTheme()
  return THEMES.find((t) => t.id === theme)?.layouts.scoreboard ?? Scoreboard
}
