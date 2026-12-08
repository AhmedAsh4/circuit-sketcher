// The scale of a proof strip, kept out of ProofPanel.tsx so that file exports components only.
const HEADROOM = 1.15 // the strip runs a little past the largest value
const MAX_LIMITS = 3 // but never past three limits, so a huge value cannot squash the rest

export type StripScale = { end: number; beforePast: boolean; afterPast: boolean }

export function stripScale(before: number | null, after: number, limit: number): StripScale {
  const end = Math.min(HEADROOM * Math.max(before ?? 0, after, limit), MAX_LIMITS * limit)
  return { end, beforePast: before !== null && before > end, afterPast: after > end }
}
