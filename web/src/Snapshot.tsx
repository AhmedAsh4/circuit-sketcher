type Props = { markedSvg: string }

export function Snapshot({ markedSvg }: Props) {
  return (
    <figure className="snapshot">
      <img alt="Circuit with problem markers"
        src={'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(markedSvg)} />
      <figcaption>Flagged parts</figcaption>
    </figure>
  )
}
