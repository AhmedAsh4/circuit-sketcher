type Props = { markedSvg: string; flagged?: boolean }

export function Snapshot({ markedSvg, flagged = true }: Props) {
  return (
    <figure className="snapshot">
      <img alt="Circuit with problem markers"
        src={'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(markedSvg)} />
      <figcaption>{flagged ? 'Flagged parts' : 'Drawing'}</figcaption>
    </figure>
  )
}
