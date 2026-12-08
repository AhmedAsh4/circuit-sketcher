// The proof: values ngspice returned before and after a fix, each on a dimension string against
// its part's limit. Only measured values appear; a missing one is said in words, never drawn.
import type { CSSProperties } from 'react'
import type { CheckResponse, Measurement } from './checkLoop'
import { stripScale } from './strip'
import { formatSI } from './units'

type Props = { before: CheckResponse | null; after: CheckResponse; touched: string[] }

const NOT_VERIFIED = 'Not verified: the simulator is unavailable.'
// Past this share of the strip the limit label sits left of its tick, so it stays inside the strip.
const FLIP_AT = 0.6

const key = (m: Measurement) => `${m.component}:${m.quantity}`
const errors = (r: CheckResponse) => r.issues.filter((i) => i.severity === 'error').length
const count = (n: number, zero: string) => (n === 0 ? zero : `${n} error${n === 1 ? '' : 's'}`)
const at = (value: number, end: number): CSSProperties => ({ ['--at' as string]: Math.min(value / end, 1) })

function summary(before: CheckResponse | null, after: CheckResponse): string {
  const now = count(errors(after), 'none')
  return before ? `${count(errors(before), 'No errors')} before, ${now} after` : `${now[0].toUpperCase()}${now.slice(1)} after`
}

type RowProps = { after: Measurement; before: Measurement | null; missing: string }
type Side = 'is-before' | 'is-after'

// A value on the strip; one past its end sits on the end, behind a break, with its figure beside it.
function Mark({ m, side, past, paired, end }: { m: Measurement; side: Side; past: boolean; paired: boolean; end: number }) {
  if (!past) return <span className={`mark ${side}`} style={at(m.value, end)} aria-hidden="true" />
  return (
    <span className={`strip-past ${side}${paired ? ' is-paired' : ''}`} aria-hidden="true">
      <span className="break" />
      <span className={`mark ${side}`} />
      <span className="num">{formatSI(m.value, m.unit)}</span>
    </span>
  )
}

function StripRow({ after, before, missing }: RowProps) {
  const limit = after.limit!
  const scale = stripScale(before?.value ?? null, after.value, limit)
  const paired = scale.beforePast && scale.afterPast
  const fig = (m: Measurement) => formatSI(m.value, m.unit)
  return (
    <li className="proof-row">
      <p className="proof-part"><span className="num">{after.component}</span>{` ${after.quantity}`}</p>
      <div className="strip">
        <span className="strip-line" aria-hidden="true" />
        <span className={`strip-limit${limit / scale.end > FLIP_AT ? ' is-flipped' : ''}`} style={at(limit, scale.end)}>
          <span className="num">{`limit ${formatSI(limit, after.unit)}`}</span>
        </span>
        {before && <Mark m={before} side="is-before" past={scale.beforePast} paired={paired} end={scale.end} />}
        <Mark m={after} side="is-after" past={scale.afterPast} paired={paired} end={scale.end} />
      </div>
      <dl className="proof-figures">
        <div><dt>Before</dt><dd className={before ? 'num is-before' : 'is-missing'}>{before ? fig(before) : missing}</dd></div>
        <div><dt>After</dt><dd className="num is-after">{fig(after)}</dd></div>
      </dl>
    </li>
  )
}

export function ProofPanel({ before, after, touched }: Props) {
  if (!after.sim.ok) {
    return <section className="proof" aria-label="Proof"><p className="note">{NOT_VERIFIED}</p></section>
  }
  const flagged = [...(before?.issues ?? []), ...after.issues].flatMap((i) => i.components)
  const shown = new Set([...touched, ...flagged])
  const rows = after.measurements.filter((m) => shown.has(m.component))
  const previous = new Map((before?.measurements ?? []).map((m) => [key(m), m]))
  // Without a simulation before the fix there is nothing to compare; with one, a part it did not measure is new.
  const missing = before?.sim.ok ? 'new part' : 'no value before the fix'
  const limited = rows.filter((m) => m.limit !== null)
  const open = rows.filter((m) => m.limit === null)
  return (
    <section className="proof" aria-label="Proof">
      <h3>Checked by ngspice</h3>
      <p className="proof-summary">{summary(before, after)}</p>
      {limited.length > 0 && (
        <ul className="proof-rows">
          {limited.map((m) => <StripRow key={key(m)} after={m} before={previous.get(key(m)) ?? null} missing={missing} />)}
        </ul>
      )}
      {open.length > 0 && (
        <table className="proof-register">
          <thead><tr><th scope="col">Part</th><th scope="col">Value</th></tr></thead>
          <tbody>
            {open.map((m) => (
              <tr key={key(m)}>
                <td><span className="num">{m.component}</span>{` ${m.quantity}`}</td>
                <td className="num">{formatSI(m.value, m.unit)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
