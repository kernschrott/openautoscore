// Gemeinsame Bausteine des Live-Scoreboards. Jedes Theme-Layout setzt sie anders zusammen und kann sie
// über `skin` (ein eigenes CSS-Modul mit denselben Klassennamen) zusätzlich gestalten: die Klasse aus
// dem Skin kommt zur Standard-Klasse dazu. Skin-Regeln unter der Wurzelklasse des Layouts schreiben
// (z.B. `.root .dart`), dann gewinnen sie unabhängig von der Ladereihenfolge der Stylesheets.
import type { ScoreboardModel } from '../../hooks/useScoreboardModel'
import { segmentValue } from '../../utils/checkout'
import { distanceMm } from '../../utils/dartboard'
import { segmentLabel } from '../../utils/segment'
import { BullOutPanel } from '../BullOutPanel'
import { DartBoard } from '../DartBoard'
import { DartPicker } from '../DartPicker'
import { cls, type Skin } from './skin'

interface PartProps {
  model: ScoreboardModel
  skin?: Skin
}

export function ThrowsLabel({ model, skin }: PartProps) {
  const { state, currentSide, currentParticipant } = model
  if (!currentParticipant) return null
  return (
    <p className={cls(skin, 'throwsLabel')}>
      Am Zug: {currentSide.name}
      {state.team_mode ? ` (${currentParticipant.name})` : ''}
    </p>
  )
}

/** Die drei Darts der Aufnahme (antippen = im Picker korrigieren) und, mit `showSum`, die Summe. */
export function DartsRow({
  model,
  skin,
  showSum = true,
}: PartProps & { showSum?: boolean }) {
  const { state, currentSide, visitSum } = model
  return (
    <div className={cls(skin, 'dartsRow')}>
      {state.current_throws.map((t, i) => (
        <button
          key={i}
          className={cls(skin, 'dart', t?.overridden && 'dartOverridden', t?.ignored && 'dartIgnored', !t && 'dartEmpty')}
          title={
            t?.ignored
              ? state.bull_out
                ? 'Alle haben schon ausgebullt – zählt nicht'
                : 'Nach dem Checkout geworfen – zählt nicht'
              : t
                ? 'Wurf korrigieren'
                : 'Wurf manuell eintragen (nicht erkannt)'
          }
          onClick={() => model.editDart(i)}
        >
          {t ? (
            state.bull_out ? (
              // Ausbullen: der Abstand zur Mitte ist der Wert, das Feld steht klein darunter.
              <>
                <span className={cls(skin, 'dartSegment')}>
                  {distanceMm(t.coords) != null ? `${distanceMm(t.coords)!.toFixed(1)} mm` : '– mm'}
                </span>
                <span className={cls(skin, 'dartValue')}>{segmentLabel(t.segment.name, t.segment.multiplier)}</span>
              </>
            ) : (
              <>
                <span className={cls(skin, 'dartSegment')}>{t.segment.multiplier === 0 ? 'Miss' : t.segment.name}</span>
                {state.mode === 'x01' && <span className={cls(skin, 'dartValue')}>{segmentValue(t.segment)}</span>}
              </>
            )
          ) : (
            <span className={cls(skin, 'dartSegment')}>+</span>
          )}
        </button>
      ))}
      {/* Summe der Aufnahme (x01): groß neben den Darts, immer da (auch bei 0), damit nichts springt. */}
      {showSum && state.mode === 'x01' && !state.bull_out && (
        <div className={cls(skin, 'visitSum', currentSide?.bust_pending && 'visitSumBust')} aria-live="polite">
          <span className={cls(skin, 'visitSumLabel')}>{currentSide?.bust_pending ? 'Bust' : 'Summe'}</span>
          <span className={cls(skin, 'visitSumValue')}>{visitSum}</span>
        </div>
      )}
    </div>
  )
}

/** Scheibe zum Korrigieren (antippen, Marker ziehen), Takeout-Stempel und Zoom-Umschalter. */
export function InteractiveBoard({ model, skin }: PartProps) {
  const { state, throwCount, zoomed } = model
  return (
    <div
      className={cls(skin, 'boardWrap')}
      title="Scheibe antippen, um einen nicht erkannten Dart einzutragen; Dart ziehen oder antippen, um ihn zu korrigieren."
    >
      <DartBoard
        throws={state.current_throws}
        selectedIndex={model.selectedDart}
        onSelectDart={model.selectDart}
        onMoveDart={model.moveDart}
        onPick={model.pickOnBoard}
        takeout={state.takeout_active}
        zoomToDarts={zoomed}
      />
      {state.takeout_active && <span className={cls(skin, 'takeoutStamp')}>TAKEOUT</span>}
      {/* Immer gerendert (ohne Darts unsichtbar): sonst schiebt er beim ersten Dart alles darunter nach unten. */}
      <button
        className={cls(skin, 'zoomBtn', throwCount === 0 && 'zoomBtnHidden')}
        onClick={model.toggleZoom}
        disabled={throwCount === 0}
        aria-hidden={throwCount === 0}
      >
        {zoomed ? 'Ganze Scheibe' : 'Zoom auf Treffer'}
      </button>
    </div>
  )
}

export function BoardHint({ model, skin }: PartProps) {
  const { boardHint, selectedDart } = model
  if (!boardHint && selectedDart === null) return null
  return (
    <p className={cls(skin, 'boardHint')}>
      {boardHint ?? `Dart ${selectedDart! + 1} ausgewählt – Zielfeld auf der Scheibe antippen (oder den Dart ziehen).`}
    </p>
  )
}

/** Takeout-Hinweis, Bestätigen-Knopf und DartPicker: steht in jedem Layout unter dem Spielstand. */
export function VisitControls({ model, skin }: PartProps) {
  const { state, currentSide } = model
  return (
    <>
      {/* Undo (#43): zurückgenommene Aufnahme wird korrigiert, Board-Darts zählen bis zum Bestätigen nicht. */}
      {state.undo_active && (
        <div className={cls(skin, 'undoBanner')} role="status">
          Aufnahme von {currentSide?.name} zurückgenommen – Darts prüfen und korrigieren, dann bestätigen. Bis dahin
          zählt das Board nicht.
        </div>
      )}
      {state.takeout_active && (
        <div className={cls(skin, 'takeoutBanner')}>
          Take-out Mode aktiv – Pfeile werden entfernt (Korrektur noch möglich)
        </div>
      )}
      {state.match_active && (
        <div className={cls(skin, 'commitRow')}>
          <button
            className={cls(skin, 'commitBtn', state.undo_active && 'commitBtnStrong')}
            onClick={model.commit}
            disabled={model.committing}
          >
            {model.committing
              ? 'Bestätige …'
              : state.undo_active
                ? '✓ Korrektur bestätigen & weiter'
                : '✓ Takeout bestätigen & weiter'}
          </button>
          {model.commitError && <p className={cls(skin, 'commitError')}>{model.commitError}</p>}
        </div>
      )}
      {model.editingIndex !== null && (
        <DartPicker onSelect={model.pickSegment} onCancel={() => model.editDart(null)} error={model.pickerError} />
      )}
    </>
  )
}

/** Ausbullen vor dem ersten Leg: Rangliste, Scheibe und Darts. */
export function BullOutView({ model, skin }: PartProps) {
  const { state } = model
  if (!state.bull_out) return null
  const thrower = state.bull_out.throwers.find((t) => t.on_turn)
  return (
    <div className={skin?.root}>
      <BullOutPanel bullOut={state.bull_out} sides={state.sides} />
      {state.match_active && (
        <div className={cls(skin, 'throws')}>
          <p className={cls(skin, 'throwsLabel')}>
            {thrower ? `Am Zug: ${thrower.player_name}` : 'Alle haben geworfen – Darts ziehen'}
          </p>
          <div className={cls(skin, 'throwsLayout')}>
            <InteractiveBoard model={model} skin={skin} />
            <DartsRow model={model} skin={skin} />
          </div>
          <BoardHint model={model} skin={skin} />
        </div>
      )}
      <VisitControls model={model} skin={skin} />
    </div>
  )
}
