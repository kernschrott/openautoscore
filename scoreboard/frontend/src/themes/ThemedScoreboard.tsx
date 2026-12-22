import { createElement } from 'react'
import type { ScoreboardProps } from '../components/Scoreboard'
import { useScoreboardLayout } from '.'

/** Live-Scoreboard im Layout des gewählten Themes. Beim Theme-Wechsel wird das Layout neu aufgebaut
 * (offene Auswahl/Picker verfallen), der Spielstand kommt ohnehin vom Backend. */
export function ThemedScoreboard(props: ScoreboardProps) {
  return createElement(useScoreboardLayout(), props)
}
