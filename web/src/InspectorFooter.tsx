// Hairline footer at the bottom of the inspector column linking to static legal/info pages.

const LINKS = [
  ['About', '/about'],
  ['Contact', '/contact'],
  ['Privacy', '/privacy'],
  ['Terms', '/terms'],
  ['Cookies', '/cookies'],
] as const

export function InspectorFooter() {
  return (
    <footer className="inspector-footer">
      <nav aria-label="Site links">
        {LINKS.map(([label, href]) => (
          <a key={href} href={href}>{label}</a>
        ))}
      </nav>
    </footer>
  )
}
