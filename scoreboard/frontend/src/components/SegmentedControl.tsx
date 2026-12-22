import styles from './SegmentedControl.module.css'

export interface SegmentedOption<T extends string> {
  value: T
  label: string
  sublabel?: string
  tag?: { text: string; color: 'success' | 'info' }
}

export function SegmentedControl<T extends string>({
  name,
  options,
  value,
  onChange,
  variant = 'segmented',
}: {
  name: string
  options: SegmentedOption<T>[]
  value: T
  onChange: (value: T) => void
  variant?: 'segmented' | 'cards'
}) {
  return (
    <div
      role="radiogroup"
      aria-label={name}
      className={variant === 'cards' ? styles.cards : styles.segmented}
    >
      {options.map((opt) => {
        const active = opt.value === value
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            className={`${variant === 'cards' ? styles.cardOption : styles.segmentedOption} ${
              active ? styles.active : ''
            }`}
            onClick={() => onChange(opt.value)}
          >
            {variant === 'cards' ? (
              <>
                <div className={styles.cardHead}>
                  <span className={styles.cardLabel}>{opt.label}</span>
                  {opt.tag && <span className={`${styles.tag} ${styles[opt.tag.color]}`}>{opt.tag.text}</span>}
                </div>
                {opt.sublabel && <p className={styles.cardSublabel}>{opt.sublabel}</p>}
              </>
            ) : (
              opt.label
            )}
          </button>
        )
      })}
    </div>
  )
}
