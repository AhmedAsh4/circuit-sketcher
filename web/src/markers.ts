import type { Issue } from './checkLoop'

const SVG_NS = 'http://www.w3.org/2000/svg'

// Circles go into the first <g>, whose transform maps CircuitJS export coordinates onto the
// drawing (docs/spikes/circuitjs-api.md), so issue coords can be used as they are.
export function addMarkers(svg: string, issues: Issue[]): string {
  const doc = new DOMParser().parseFromString(svg, 'image/svg+xml')
  const g = doc.documentElement.localName === 'svg' ? doc.querySelector('g') : null
  if (!g || doc.querySelector('parsererror')) return svg
  for (const issue of issues) {
    for (const [x, y] of issue.coords) {
      const circle = doc.createElementNS(SVG_NS, 'circle')
      for (const [k, v] of Object.entries({ cx: x, cy: y, r: 14, fill: 'none', stroke: '#d00', 'stroke-width': 3 }))
        circle.setAttribute(k, String(v))
      const title = doc.createElementNS(SVG_NS, 'title')
      title.textContent = issue.message
      circle.appendChild(title)
      g.appendChild(circle)
    }
  }
  return new XMLSerializer().serializeToString(doc)
}
