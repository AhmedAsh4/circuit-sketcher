import type { Issue } from './checkLoop'
import { TOKEN_HEX } from './circuitjs'

const SVG_NS = 'http://www.w3.org/2000/svg'

// The snapshot is shown as an <img>, which page CSS cannot reach, so the flag style rides
// inside the SVG: a red pencil ring, the one colour reserved for problems.
const FLAG_STYLE = `.flag { fill: none; stroke: ${TOKEN_HEX.pencil}; stroke-width: 3; }`

// Circles go into the first <g>, whose transform maps CircuitJS export coordinates onto the
// drawing (docs/spikes/circuitjs-api.md), so issue coords can be used as they are.
export function addMarkers(svg: string, issues: Issue[]): string {
  const doc = new DOMParser().parseFromString(svg, 'image/svg+xml')
  const g = doc.documentElement.localName === 'svg' ? doc.querySelector('g') : null
  if (!g || doc.querySelector('parsererror')) return svg
  const style = doc.createElementNS(SVG_NS, 'style')
  style.textContent = FLAG_STYLE
  doc.documentElement.insertBefore(style, doc.documentElement.firstChild)
  for (const issue of issues) {
    for (const [x, y] of issue.coords) {
      const circle = doc.createElementNS(SVG_NS, 'circle')
      for (const [k, v] of Object.entries({ cx: x, cy: y, r: 14, class: 'flag' }))
        circle.setAttribute(k, String(v))
      const title = doc.createElementNS(SVG_NS, 'title')
      title.textContent = issue.message
      circle.appendChild(title)
      g.appendChild(circle)
    }
  }
  return new XMLSerializer().serializeToString(doc)
}
