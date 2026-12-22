import base from '../Scoreboard.module.css'

/** CSS-Modul eines Themes mit denselben Klassennamen wie Scoreboard.module.css (siehe parts.tsx). */
export type Skin = Readonly<Record<string, string>>

/** Klassen aus dem Standard-Stylesheet plus (falls vorhanden) aus dem Skin. */
export function cls(skin: Skin | undefined, ...names: (string | false | null | undefined)[]) {
  return names
    .filter((n): n is string => !!n)
    .flatMap((n) => [base[n], skin?.[n]])
    .filter(Boolean)
    .join(' ')
}
