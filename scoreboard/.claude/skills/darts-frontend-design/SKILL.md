---
name: darts-frontend-design
description: Design-Konventionen (dunkles Navy-Theme, Gradient-Karten, Pill-Badges, Page-Pattern), wiederverwendbare Komponenten und Verifikations-Workflow für das scoreboard React/CSS-Modules-Frontend. Nutzen bei jeder UI/UX- bzw. Frontend-Design-Arbeit in diesem Repo -- neue Screens, Redesigns, CSS-Änderungen, neue Komponenten.
---

# Frontend-Design-Konventionen (scoreboard)

Grundlage: dunkles Navy-Theme, Gradient-Karten pro Spieler, Pill-Badges,
großzügige Kachel-Grids für Auswahl-Screens. Eigene
Assets/Dartboard-Grafik, dieselbe
Design-Sprache mit den Mitteln des Projekts (CSS Modules, System-Font, keine
neuen Libraries ohne Rücksprache).

## Design-Tokens (`frontend/src/index.css`)

Dark-first: `:root` trägt die dunklen Werte, `:root[data-theme='light']` (und die
übrigen Themes) überschreiben sie; das Theme setzt `hooks/useTheme.ts` am `<html>`. Immer ein bestehendes Token
verwenden, bevor ein neuer Einzelwert hartcodiert wird; taucht ein neuer Wert
ein zweites Mal auf, in die Skala aufnehmen statt zu duplizieren.

| Token | Zweck |
|---|---|
| `--bg` | Seitenhintergrund |
| `--surface` / `--surface-alt` | Karten/Panels (alt = etwas heller, für verschachtelte Elemente) |
| `--border` | Rahmenfarbe |
| `--text` / `--text-muted` | Haupt-/Sekundärtext |
| `--accent` / `--accent-soft` | Fokus, Links, aktive Zustände (Lila) |
| `--success` | Grüner Tag (z.B. X01) |
| `--info` | Blauer Tag (z.B. Cricket), sekundäre Aktions-Buttons |
| `--danger` | Fehler/Bust |
| `--radius-sm/md/lg` | 8/14/20px |
| `--space-1..6` | 0.25rem – 2rem Abstandsskala |
| `--side-gradient-1..4` | Magenta→Lila, Teal→Grün, Amber→Orange, Blau→Indigo — **ausschließlich** für Spieler-/Seiten-Identität (Scoreboard-Karten je Seite/Team), zyklisch über bis zu 4 Seiten |
| `--cta-gradient` | Pink→Orange — **ausschließlich** für die eine primäre Aktion pro Screen (z.B. "Match starten"). Nie für Seiten-Karten verwenden, sonst verliert sich die visuelle Unterscheidung CTA vs. Spieler. |

Weitere Tokens (2026-11): `--board-*` (Scheibenfarben), `--font-body`/`--font-display`/`--font-digits`,
`--glow`, `--seg-glow`/`--seg-off` (`SevenSegment`), `--on-strong` (Text auf CTA-/Akzent-/Status-Flächen
statt fest `#fff`). Neue Farben immer als Token, sonst sehen Retro/Cyberpunk falsch aus.

## Themes

Standard dunkel/hell, Retro, Cyberpunk (Auswahl in Einstellungen, `hooks/useTheme.ts`, Tokens je Theme in
`themes/<id>/tokens.css`). Retro und Cyberpunk bringen ein eigenes Live-Scoreboard mit (`themes/index.ts`).
Bei Änderungen am Live-Bild: Logik in `hooks/useScoreboardModel.ts`, wiederverwendbare Teile in
`components/scoreboard/parts.tsx`, und das Markup in **allen** Layouts nachziehen (`Scoreboard.tsx`,
`themes/retro/RetroScoreboard.tsx`, `themes/cyberpunk/CyberScoreboard.tsx`). Details: `scoreboard/README.md`,
Abschnitt „Themes“.

**Migrationsstatus:** Die Tokens sind additiv eingeführt (2026-09-27). Nur
neue/umgeschriebene Dateien (`SegmentedControl`, `StartMenu`, `MatchSetup`)
nutzen sie bisher. `Scoreboard`/`CricketBoard` sind teilweise migriert
(Wurf-Badges bzw. Cricket-Tabelle nutzen `--space-*`, Stand 2026-09-29), die
Spielerkarten und `PlayersPage` noch nicht — beim nächsten Anfassen dieser
Dateien opportunistisch nachziehen, nicht separat vorziehen.

## Container-Pattern: einheitlich "Page"

Ein Pattern für alle Screens: `max-width: 960px`, `margin: 0 auto`, Padding
über `--space-*`. Kein schmales zentriertes Card-Pattern mehr (gab es früher
für StartMenu/MatchSetup, ist jetzt vereinheitlicht). Für einen fokussierten
Landing-Screen (z.B. StartMenu) darf der Inhalt innerhalb der Page zentriert
sein; Listen-/Formular-Screens (z.B. PlayersPage, MatchSetup-Setup-Screen)
sind linksbündig mit Titel oben.

## Touch-Targets

Die App läuft tableside auf Tablet/Laptop direkt neben der Dartscheibe, oft
in gedämpftem Licht — keine Desktop-Dichte. Interaktive Elemente mindestens
~48px Höhe (`SegmentedControl`, Buttons, Selects in `MatchSetup`), primäre
Aktionen (Start-Buttons) noch größer (~56px).

## Wiederverwendbare Komponenten

- **`SegmentedControl`** (`frontend/src/components/SegmentedControl.tsx`):
  generische "eine von N Optionen wählen"-Komponente, zwei Varianten:
  - `variant="segmented"` — kompakte Pill-Reihe (z.B. Einzeln/Team, Spieleranzahl).
  - `variant="cards"` — große Kacheln mit Titel + optionalem Farb-Tag
    (`success`/`info`) + Sublabel (z.B. Modus-Auswahl X01/Cricket).
  Vor jeder neuen Tab-/Toggle-/Auswahl-UI zuerst prüfen, ob sich das damit
  abdecken lässt, statt eine neue Variante zu erfinden.

## Wizard-/Mehrschritt-Pattern

Ab ca. 3 gruppierten Entscheidungen (Modus, Team/Anzahl, Spieler, Optionen)
lieber in mehrere fokussierte Screens aufteilen statt eine dichte Karte mit
allem gleichzeitig zu bauen (siehe `MatchSetup.tsx`: Modus-Grid-Screen →
Setup-Screen). Noch **keine** eigene Wizard-Shell-/Step-Indicator-Komponente
extrahieren, solange es nur diesen einen Mehrschritt-Flow gibt (YAGNI) — erst
beim zweiten tatsächlichen Bedarf.

## Copy

Deutsch, direkt/informell. Screen-Titel GROSSGESCHRIEBEN, fett,
`letter-spacing` (`.title`-Klassen-Beispiele in `MatchSetup.module.css`).
Fließtext/Labels normal Groß-/Kleinschreibung.

## Branding

`frontend/public/favicon.svg` ist das App-Logo — per `<img src="/favicon.svg" />`
für sichtbares Branding auf ruhigen Screens (Start-Menü, leere Zustände)
wiederverwenden, nicht in dichter In-Match-UI.

## Offene Folgearbeit (nicht Teil dieser Skill, nur als Hinweis)

Scoreboard/CricketBoard und eine Post-Match-Statistik-Ansicht sollen auf
dieselben Gradient-/Pill-Tokens umgestellt werden (Referenz-Screenshots
zeigten das ebenfalls) — noch nicht umgesetzt, kein Auto-Trigger, erst wenn
explizit angefragt.

## Verifikation

Nach jeder Frontend-Änderung, aus `frontend/`:
```bash
npx tsc -b --noEmit
npx oxlint
npm run build
```
`tsc`/`oxlint` prüfen keine `.module.css` — `npm run build` ist das einzige
automatisierte Signal für falsche CSS-Modul-Klassennamen oder kaputte
Asset-Pfade. **Keinen Dev-Server starten oder Browser öffnen ohne explizite
Nutzeranfrage** — das hat in dieser Session bereits einmal die Browser-Session
des Nutzers gestört. Finale visuelle Abnahme ist Sache des Nutzers.

## Präzedenz

Eine explizite Anweisung des Nutzers für die aktuelle Aufgabe hat Vorrang vor
dieser Skill — bei Abweichung kurz benennen, dass und warum davon abgewichen
wird.
