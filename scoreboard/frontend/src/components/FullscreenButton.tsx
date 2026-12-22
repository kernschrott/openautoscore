import { useEffect, useRef, useState } from 'react'
import styles from './FullscreenButton.module.css'

const HIDE_AFTER_MS = 3000

/**
 * Schaltet den Browser-Vollbildmodus um. Der Button erscheint nur bei Mausbewegung im Fenster und blendet sich nach
 * einer Weile wieder aus (auch im Vollbild). Ohne Fullscreen API (z. B. iPhone-Safari) wird nichts angezeigt.
 */
export function FullscreenButton() {
  const [active, setActive] = useState(() => !!document.fullscreenElement)
  useEffect(() => {
    const onChange = () => setActive(!!document.fullscreenElement)
    document.addEventListener('fullscreenchange', onChange)
    return () => document.removeEventListener('fullscreenchange', onChange)
  }, [])

  const [visible, setVisible] = useState(false)
  const hovered = useRef(false)
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined
    const hide = () => {
      clearTimeout(timer)
      setVisible(false)
    }
    const show = () => {
      setVisible(true)
      clearTimeout(timer)
      timer = setTimeout(() => {
        if (!hovered.current) setVisible(false)
      }, HIDE_AFTER_MS)
    }
    document.addEventListener('mousemove', show)
    document.addEventListener('pointerdown', show)
    document.documentElement.addEventListener('mouseleave', hide)
    return () => {
      clearTimeout(timer)
      document.removeEventListener('mousemove', show)
      document.removeEventListener('pointerdown', show)
      document.documentElement.removeEventListener('mouseleave', hide)
    }
  }, [])

  if (!document.documentElement.requestFullscreen) return null

  function toggle() {
    const action = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()
    action.catch(() => {})
  }

  const label = active ? 'Vollbild beenden' : 'Vollbild'
  return (
    <button
      className={`${styles.button} ${visible ? styles.visible : ''}`}
      onClick={toggle}
      onMouseEnter={() => (hovered.current = true)}
      onMouseLeave={() => (hovered.current = false)}
      onFocus={() => setVisible(true)}
      onBlur={() => setVisible(false)} aria-label={label} title={label}>
      {active ? '⤡' : '⤢'}
    </button>
  )
}
