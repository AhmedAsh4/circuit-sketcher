import ledNoGround from './led_no_ground.xml?raw'
import ledNoResistor from './led_no_resistor.xml?raw'
import ledOk from './led_ok.xml?raw'
import ledOvercurrent from './led_overcurrent.xml?raw'
import noninvertingLiftedGround from './noninverting_lifted_ground.xml?raw'
import npnFloatingBase from './npn_floating_base.xml?raw'
import opampFloatingInput from './opamp_floating_input.xml?raw'
import rcLowpass from './rc_lowpass.xml?raw'
import twoLedBranches from './two_led_branches.xml?raw'

export type Example = { id: string; name: string; level: 'starter' | 'harder'; xml: string }

// Written by scripts/build_gallery.py from our own hand-built circuits.
export const GALLERY: readonly Example[] = [
  { id: 'led_no_resistor', name: 'LED with no resistor', level: 'starter', xml: ledNoResistor },
  { id: 'led_ok', name: 'LED with resistor', level: 'starter', xml: ledOk },
  { id: 'opamp_floating_input', name: 'Op-amp with a floating input', level: 'starter', xml: opampFloatingInput },
  { id: 'rc_lowpass', name: 'RC low-pass filter', level: 'starter', xml: rcLowpass },
  { id: 'led_overcurrent', name: 'LED with a resistor too small', level: 'harder', xml: ledOvercurrent },
  { id: 'two_led_branches', name: 'Two LEDs, one unprotected', level: 'harder', xml: twoLedBranches },
  { id: 'npn_floating_base', name: 'Transistor switch with its base cut', level: 'harder', xml: npnFloatingBase },
  { id: 'noninverting_lifted_ground', name: 'Amplifier with its gain resistor lifted', level: 'harder', xml: noninvertingLiftedGround },
  { id: 'led_no_ground', name: 'LED circuit with two faults', level: 'harder', xml: ledNoGround },
]
