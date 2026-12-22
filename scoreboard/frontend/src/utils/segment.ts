/** Lesbare Kurzform eines Wurfs für Tabellen: `S20`, `T5`, `D16`, `25`, `BULL`, `MISS`. */
export function segmentLabel(name: string, multiplier: number): string {
  if (name === 'SB') return '25'
  if (name === 'DB') return 'BULL'
  if (multiplier === 0) return 'MISS'
  return name
}
