import ledNoResistor from './led_no_resistor.xml?raw'
import ledOk from './led_ok.xml?raw'
import opampFloatingInput from './opamp_floating_input.xml?raw'
import rcLowpass from './rc_lowpass.xml?raw'

export type Example = { id: string; name: string; xml: string }

// Written by scripts/build_gallery.py from our own hand-built circuits.
export const GALLERY: readonly Example[] = [
  { id: 'led_no_resistor', name: 'LED with no resistor', xml: ledNoResistor },
  { id: 'led_ok', name: 'LED with resistor', xml: ledOk },
  { id: 'opamp_floating_input', name: 'Op-amp with a floating input', xml: opampFloatingInput },
  { id: 'rc_lowpass', name: 'RC low-pass filter', xml: rcLowpass },
]
