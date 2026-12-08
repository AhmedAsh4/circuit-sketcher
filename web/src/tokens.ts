// Hex copies of tokens from styles/tokens.css, for places CSS cannot reach: the CircuitJS URL
// and the snapshot SVG (an <img>, so page variables do not apply). tokens.test.ts converts each
// token's OKLCH value and checks the hex, so a change in tokens.css that is not repeated here fails.
export const TOKENS = {
  ink: { css: '--color-ink', hex: '#0d3970' },
  pencil: { css: '--color-pencil', hex: '#a50002' },
  success: { css: '--color-success', hex: '#21763c' },
  voltNegative: { css: '--color-volt-negative', hex: '#6b4e3a' },
  select: { css: '--color-select', hex: '#0073cf' },
  paper3: { css: '--color-paper-3', hex: '#e2e9ee' },
} as const

type TokenName = keyof typeof TOKENS
export const TOKEN_HEX = Object.fromEntries(
  Object.entries(TOKENS).map(([k, t]) => [k, t.hex]),
) as { readonly [K in TokenName]: (typeof TOKENS)[K]['hex'] }

// CircuitJS accepts only #rrggbb here: any other string keeps the text but leaves red, green
// and blue at 0, so every wire would draw black (Color.ts in the pinned source).
export const CJS_COLORS = {
  neutralColor: TOKEN_HEX.ink, // wires near 0 V, which is most of a drawing
  positiveColor: TOKEN_HEX.success,
  negativeColor: TOKEN_HEX.voltNegative, // brown, never red: red is the pencil's alone
  selectColor: TOKEN_HEX.select,
  currentColor: TOKEN_HEX.paper3, // pale dots read as moving gaps on an ink wire
} as const
