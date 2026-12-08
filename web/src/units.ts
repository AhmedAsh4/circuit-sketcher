// One format for every figure on screen: three significant figures, an SI prefix from p to M,
// one space before the unit. Set it in tabular numerals (`.num`) wherever it appears.
export type Unit = 'A' | 'W' | 'V' | 'ohm'

const PREFIXES: [scale: number, prefix: string][] = [
  [1e6, 'M'], [1e3, 'k'], [1, ''], [1e-3, 'm'], [1e-6, 'µ'], [1e-9, 'n'], [1e-12, 'p'],
]
const SYMBOLS: Record<Unit, string> = { A: 'A', W: 'W', V: 'V', ohm: 'Ω' }

export function formatSI(value: number, unit: Unit): string {
  const symbol = SYMBOLS[unit]
  if (!Number.isFinite(value)) return `${value} ${symbol}`
  if (value === 0) return `${(0).toPrecision(3)} ${symbol}`
  const found = PREFIXES.findIndex(([scale]) => Math.abs(value) >= scale)
  let i = found < 0 ? PREFIXES.length - 1 : found
  let digits = (value / PREFIXES[i][0]).toPrecision(3)
  // Rounding can carry into the next prefix: 999.96 is 1.00 k, not 1000.
  if (i > 0 && Math.abs(Number(digits)) >= 1000) {
    i -= 1
    digits = (value / PREFIXES[i][0]).toPrecision(3)
  }
  // Past the ends of the range: whole megas above, and zero below a thousandth of a pico.
  if (digits.includes('e')) digits = i === 0 ? (value / PREFIXES[0][0]).toFixed(0) : (0).toPrecision(3)
  return `${digits} ${PREFIXES[i][1]}${symbol}`
}
