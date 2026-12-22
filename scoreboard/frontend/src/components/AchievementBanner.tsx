import confetti from 'canvas-confetti'
import { useEffect } from 'react'
import type { Achievement } from '../utils/achievements'
import styles from './AchievementBanner.module.css'

export function AchievementBanner({ achievement, id }: { achievement: Achievement; id: number }) {
  const legendary = achievement.tier === 'legendary'

  useEffect(() => {
    if (!legendary) return
    confetti({ particleCount: 90, spread: 90, startVelocity: 45, origin: { y: 0.25 }, colors: ['#d4af37', '#facc15', '#f3f4f6'] })
  }, [id, legendary])

  return (
    <div className={`${styles.banner} ${styles[achievement.tier]}`} key={id} role="status">
      <span className={styles.headline}>{achievement.title}</span>
      <span className={styles.caption}>{achievement.caption}</span>
    </div>
  )
}
