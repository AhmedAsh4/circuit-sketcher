type Props = { markedSvg: string }

export function Snapshot({ markedSvg }: Props) {
  return (
    <img className="snapshot" alt="Circuit with problem markers"
      src={'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(markedSvg)} />
  )
}
