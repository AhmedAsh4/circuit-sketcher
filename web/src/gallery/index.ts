import ledNoResistor from './led_no_resistor.xml?raw'
import ledOk from './led_ok.xml?raw'
import opampFloatingInput from './opamp_floating_input.xml?raw'
import rcLowpass from './rc_lowpass.xml?raw'

export type Example = { name: string; xml: string }

// Written by scripts/build_gallery.py from our own hand-built circuits.
export const GALLERY: readonly Example[] = [
  { name: 'LED with no resistor', xml: ledNoResistor },
  { name: 'LED with resistor', xml: ledOk },
  { name: 'Op-amp with a floating input', xml: opampFloatingInput },
  { name: 'RC low-pass filter', xml: rcLowpass },
]
