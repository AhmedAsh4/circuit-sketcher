// Edit ops from the agent, in plain words, and the one number in an op the user may change.

export type Component = { id: string; kind: string; pins: Record<string, string>; params: Record<string, unknown> }
export type EditOp =
  | { op: 'add_component'; component: Component }
  | { op: 'remove_component'; component: string }
  | { op: 'set_param'; component: string; param: string; value: unknown }
  | { op: 'reconnect_pin'; component: string; pin: string; node: string }
export type Proposal = { ops: EditOp[]; reason: string }
export type Decision = { type: 'approve' } | { type: 'reject'; reason?: string } | { type: 'edit'; ops: EditOp[] }

const PREFIXES: [number, string][] = [[1e9, 'G'], [1e6, 'M'], [1e3, 'k'], [1, ''], [1e-3, 'm'], [1e-6, 'u'], [1e-9, 'n'], [1e-12, 'p']]

export function formatSi(value: number, unit: string): string {
  if (value === 0 || !Number.isFinite(value)) return `${value} ${unit}`
  const [scale, prefix] = PREFIXES.find(([s]) => Math.abs(value) >= s * 0.9995) ?? PREFIXES[PREFIXES.length - 1]
  return `${Number((value / scale).toPrecision(3))} ${prefix}${unit}`
}

const KIND_WORDS: Record<string, string> = {
  led: 'LED', opamp: 'op-amp', timer555: '555 timer', vsource: 'voltage source', isource: 'current source',
  npn: 'NPN transistor', pnp: 'PNP transistor',
}
const PARAM_WORDS: Record<string, string> = {
  r: 'resistance', c: 'capacitance', l: 'inductance', vf: 'forward voltage', if_max: 'maximum current', dc: 'DC voltage',
}
const PARAM_UNITS: Record<string, string> = { r: 'ohm', c: 'F', l: 'H', vf: 'V', if_max: 'A', dc: 'V' }
// The value shown (and editable) for a newly added part.
const MAIN_PARAM: Record<string, string> = { resistor: 'r', capacitor: 'c', inductor: 'l', vsource: 'dc', isource: 'dc' }
// Parameters the circuit schema requires to be above zero.
const POSITIVE = new Set(['r', 'c', 'l', 'vf', 'if_max'])

const num = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const valueText = (param: string, v: unknown) => (num(v) && PARAM_UNITS[param] ? formatSi(v, PARAM_UNITS[param]) : String(v))

function pinsText(pins: Record<string, string>): string {
  const nodes = Object.entries(pins)
  if (nodes.length === 2) return `between ${nodes[0][1]} and ${nodes[1][1]}`
  return `with ${nodes.map(([pin, node]) => `${pin} on ${node}`).join(', ')}`
}

export function describeOp(op: EditOp): string {
  switch (op.op) {
    case 'add_component': {
      const { id, kind, pins, params } = op.component
      const main = MAIN_PARAM[kind]
      const value = main !== undefined && params[main] !== undefined ? ` (${valueText(main, params[main])})` : ''
      return `Add ${KIND_WORDS[kind] ?? kind} ${id}${value} ${pinsText(pins)}`
    }
    case 'remove_component':
      return `Remove ${op.component}`
    case 'set_param':
      return `Set ${op.component} ${PARAM_WORDS[op.param] ?? op.param} to ${valueText(op.param, op.value)}`
    case 'reconnect_pin':
      return `Move pin ${op.pin} of ${op.component} to node ${op.node}`
  }
}

// One op as the cells of a register row: what changes, on which part, and how. The value is separate.
export type OpRow = { change: string; part: string; detail: string }

export function describeParts(op: EditOp): OpRow {
  switch (op.op) {
    case 'add_component': {
      const { id, kind, pins } = op.component
      return { change: 'Add', part: id, detail: `${KIND_WORDS[kind] ?? kind} ${pinsText(pins)}` }
    }
    case 'remove_component':
      return { change: 'Remove', part: op.component, detail: '' }
    case 'set_param':
      return { change: 'Set', part: op.component, detail: PARAM_WORDS[op.param] ?? op.param }
    case 'reconnect_pin':
      return { change: 'Move', part: op.component, detail: `pin ${op.pin} to node ${op.node}` }
  }
}

// The value an op carries, in words with its unit, or null when it carries none.
export function opValueText(op: EditOp): string | null {
  if (op.op === 'add_component') {
    const main = MAIN_PARAM[op.component.kind]
    return main !== undefined && op.component.params[main] !== undefined ? valueText(main, op.component.params[main]) : null
  }
  return op.op === 'set_param' ? valueText(op.param, op.value) : null
}

// The parts an approved list of ops touches, in first-seen order.
export function touchedParts(ops: EditOp[]): string[] {
  return [...new Set(ops.map((op) => (op.op === 'add_component' ? op.component.id : op.component)))]
}

export type NumberField = { label: string; unit: string; value: number; positive: boolean }

// The number field for an op, or null when the op has no plain number to change.
export function numberField(op: EditOp): NumberField | null {
  if (op.op === 'add_component') {
    const { id, kind, params } = op.component
    const param = MAIN_PARAM[kind]
    const value = param === undefined ? undefined : params[param]
    if (param === undefined || !num(value)) return null
    return { label: `${id} ${PARAM_WORDS[param]}`, unit: PARAM_UNITS[param], value, positive: POSITIVE.has(param) }
  }
  if (op.op === 'set_param' && num(op.value)) {
    return { label: `${op.component} ${PARAM_WORDS[op.param] ?? op.param}`, unit: PARAM_UNITS[op.param] ?? '', value: op.value, positive: POSITIVE.has(op.param) }
  }
  return null
}

// A copy of the op carrying `value`; the original is left alone.
export function withNumber(op: EditOp, value: number): EditOp {
  if (op.op === 'add_component') {
    const param = MAIN_PARAM[op.component.kind]
    return { ...op, component: { ...op.component, params: { ...op.component.params, [param]: value } } }
  }
  if (op.op === 'set_param') return { ...op, value }
  return op
}
