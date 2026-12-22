import { useEffect, useState } from 'react'
import { createPlayer, deletePlayer, listPlayers, updatePlayer } from '../api/client'
import type { Player } from '../types'
import styles from './PlayersPage.module.css'

export function PlayersPage({ onBack }: { onBack: () => void }) {
  const [players, setPlayers] = useState<Player[]>([])
  const [loading, setLoading] = useState(true)
  const [newName, setNewName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editingName, setEditingName] = useState('')

  async function refresh() {
    setPlayers(await listPlayers())
  }

  useEffect(() => {
    refresh()
      .catch((e) => setError(e instanceof Error ? e.message : 'Laden fehlgeschlagen'))
      .finally(() => setLoading(false))
  }, [])

  async function handleAdd() {
    const name = newName.trim()
    if (!name) return
    try {
      await createPlayer(name)
      setNewName('')
      setError(null)
      await refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Anlegen fehlgeschlagen')
    }
  }

  function startEdit(player: Player) {
    setEditingId(player.id)
    setEditingName(player.name)
  }

  async function saveEdit() {
    if (editingId === null) return
    const name = editingName.trim()
    if (!name) {
      setEditingId(null)
      return
    }
    try {
      await updatePlayer(editingId, name)
      setEditingId(null)
      await refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Speichern fehlgeschlagen')
    }
  }

  async function handleDelete(player: Player) {
    if (!confirm(`${player.name} wirklich löschen?`)) return
    try {
      await deletePlayer(player.id)
      await refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Löschen fehlgeschlagen')
    }
  }

  return (
    <div className={styles.page}>
      <button className={styles.backBtn} onClick={onBack}>
        ← Zurück
      </button>
      <h1 className={styles.title}>Spieler</h1>

      <div className={styles.addRow}>
        <input
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleAdd()}
          placeholder="Neuer Spielername"
        />
        <button className={styles.addBtn} onClick={handleAdd} disabled={!newName.trim()}>
          Anlegen
        </button>
      </div>

      {error && <p className={styles.error}>{error}</p>}

      {!loading && players.length === 0 && <p className={styles.empty}>Noch keine Spieler angelegt.</p>}

      {players.length > 0 && (
        <div className={styles.tableWrap}>
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Ø 3-Dart</th>
                <th>Spiele</th>
                <th>S/N</th>
                <th>Legs</th>
                <th>180er</th>
                <th>Best Finish</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {players.map((p) => (
                <tr key={p.id}>
                  <td className={styles.nameCell} onClick={() => startEdit(p)}>
                    {editingId === p.id ? (
                      <input
                        className={styles.nameInput}
                        autoFocus
                        value={editingName}
                        onChange={(e) => setEditingName(e.target.value)}
                        onBlur={saveEdit}
                        onKeyDown={(e) => e.key === 'Enter' && saveEdit()}
                        onClick={(e) => e.stopPropagation()}
                      />
                    ) : (
                      p.name
                    )}
                  </td>
                  <td>{p.three_dart_avg.toFixed(1)}</td>
                  <td>{p.matches_played}</td>
                  <td>
                    {p.matches_won}/{p.matches_lost}
                  </td>
                  <td>
                    {p.legs_won}/{p.legs_played}
                  </td>
                  <td>{p.count_180}</td>
                  <td>{p.best_finish}</td>
                  <td>
                    <div className={styles.actions}>
                      <button className={styles.actionBtn} onClick={() => handleDelete(p)}>
                        Löschen
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
