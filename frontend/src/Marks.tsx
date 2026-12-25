const KINDS: Record<string, string> = { veg: 'Veg', egg: 'Has egg', nonveg: 'Non-veg' }

/** The square on Indian food packets: a green dot for veg, a red triangle for non-veg. */
export function VegMark({ kind }: { kind: string }) {
  return (
    <svg className={`veg-mark ${kind}`} viewBox="0 0 16 16" role="img" aria-label={KINDS[kind]}>
      <title>{KINDS[kind]}</title>
      <rect x="1" y="1" width="14" height="14" rx="2" />
      {kind === 'nonveg' ? <path d="M8 4.2 12 11.4H4Z" /> : <circle cx="8" cy="8" r="3.5" />}
    </svg>
  )
}

export function Rating({ value }: { value: number }) {
  return <span className={value < 4 ? 'rating low' : 'rating'}>{value.toFixed(1)} ★</span>
}

export function Clock() {
  return (
    <svg className="clock" viewBox="0 0 16 16" aria-hidden="true">
      <circle cx="8" cy="8" r="6.2" />
      <path d="M8 4.6V8l2.4 1.6" />
    </svg>
  )
}

/** Rides along the order's stages. */
export function Scooter() {
  return (
    <svg className="scooter" viewBox="0 0 44 30" aria-hidden="true">
      <rect className="box" x="3" y="4" width="13" height="11" rx="2" />
      <path className="body" d="M5 17h14l2 4h7l4-13h-4M32 8l5 13" />
      <circle className="wheel" cx="10" cy="23.5" r="4.5" />
      <circle className="wheel" cx="37" cy="23.5" r="4.5" />
    </svg>
  )
}
