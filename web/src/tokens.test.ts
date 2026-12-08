/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { TOKENS } from './tokens'

// The colours live in three places: styles/tokens.css, the CircuitJS skin's own :root (the
// iframe is another document) and the hex copies in tokens.ts. These tests catch drift.
// Read from disk: Vitest turns a CSS `?raw` import into an empty string.
function colorDecls(path: string): Map<string, string> {
  const css = readFileSync(new URL(path, import.meta.url), 'utf-8').replace(/\/\*[\s\S]*?\*\//g, '')
  return new Map([...css.matchAll(/(--color-[\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]))
}

const TOKENS_CSS = colorDecls('./styles/tokens.css')
const SKIN_CSS = colorDecls('../public/circuitjs-skin.css')

// OKLCH to sRGB hex (Bjorn Ottosson's OKLab matrices), clamped to the gamut.
function oklchToHex(value: string): string {
  const m = /^oklch\(\s*([\d.]+)%\s+([\d.]+)\s+([\d.]+)\s*\)$/.exec(value)
  if (!m) throw new Error(`not a plain oklch(): ${value}`)
  const [L, C, h] = [Number(m[1]) / 100, Number(m[2]), (Number(m[3]) * Math.PI) / 180]
  const a = C * Math.cos(h), b = C * Math.sin(h)
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const mm = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3
  const rgb = [
    4.0767416621 * l - 3.3077115913 * mm + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * mm - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * mm + 1.707614701 * s,
  ]
  return '#' + rgb.map((x) => {
    const c = Math.min(1, Math.max(0, x))
    const g = c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055
    return Math.round(g * 255).toString(16).padStart(2, '0')
  }).join('')
}

describe('colour tokens stay in step', () => {
  it('the CircuitJS skin repeats tokens.css word for word', () => {
    expect(SKIN_CSS.size).toBeGreaterThan(0)
    for (const [name, value] of SKIN_CSS) expect(`${name}: ${value}`).toBe(`${name}: ${TOKENS_CSS.get(name)}`)
  })

  it('each hex in tokens.ts is its token converted', () => {
    for (const { css, hex } of Object.values(TOKENS)) {
      const value = TOKENS_CSS.get(css)
      expect(value, css).toBeDefined()
      expect(`${css} ${oklchToHex(value!)}`).toBe(`${css} ${hex}`)
    }
  })
})
