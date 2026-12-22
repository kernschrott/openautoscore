import confetti from 'canvas-confetti'
import { useEffect, useRef } from 'react'
import type { Achievement } from '../utils/achievements'
import { LaurelWreath } from './LaurelWreath'
import styles from './WinnerCelebration.module.css'

const COLORS = ['#d4af37', '#facc15', '#7c3aed', '#a78bfa', '#f3f4f6']
const BURSTS_MS = [500, 900, 1300] // nach dem Kranz-Einflug, dann Schluss

export function WinnerCelebration({ name, achievement }: { name: string; achievement?: Achievement | null }) {
  const wreathRef = useRef<HTMLDivElement>(null)

  // Ein kurzer Konfetti-Stoß zum Sieg statt Dauerfeuer (#42: der Screen soll ruhig sein),
  // bei "Bewegung reduzieren" gar keiner.
  useEffect(() => {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    const fire = () => {
      const el = wreathRef.current
      if (!el) return
      const rect = el.getBoundingClientRect()
      const origin = {
        x: (rect.left + rect.width / 2) / window.innerWidth,
        y: (rect.top + rect.height / 2) / window.innerHeight,
      }
      confetti({ particleCount: 40, startVelocity: 34, spread: 120, ticks: 180, origin, colors: COLORS, scalar: 0.9 })
    }

    const timers = BURSTS_MS.map((ms) => setTimeout(fire, ms))
    return () => timers.forEach(clearTimeout)
  }, [name])

  return (
    <div className={styles.box}>
      <div className={styles.wreathWrap} ref={wreathRef}>
        <LaurelWreath size="100%" />
        <span className={styles.stamp}>{name}</span>
      </div>
      <p className={styles.subtitle}>gewinnt – Match beendet</p>
      {achievement && (
        <p className={styles.achievement}>
          {achievement.title} · {achievement.caption}
        </p>
      )}
    </div>
  )
}
