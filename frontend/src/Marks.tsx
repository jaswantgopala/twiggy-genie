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

/** Genie's lamp */
export function Lamp() {
  return (
    <svg className="lamp" viewBox="0 0 32 32" aria-hidden="true">
      <circle cx="16" cy="16" r="16" />
      <path d="M7 14.5c2.2 0 3.6 1 5 2.3h9.2c1.6 0 2.6-1 4.3-1.2-.3 3.6-3.4 6.2-7.2 6.4v1.4h2.4v1.4h-9.4v-1.4h2.4V22c-3.8-.4-5.9-3.4-6.7-7.5Z" />
      <path d="M13.5 15.6c.2-1.6 1.3-2.5 3-2.5s2.8.9 3 2.5Z" />
      <path className="smoke" d="M7.2 12.4c-1.4-1.8 1.4-2.6.4-4.6" />
    </svg>
  )
}

/** Falls once when an order arrives. */
export function Confetti() {
  return (
    <div className="confetti" aria-hidden="true">
      {Array.from({ length: 28 }, (_, i) => (
        <i
          key={i}
          style={{
            left: `${(i * 37) % 100}%`,
            animationDelay: `${((i * 53) % 70) / 100}s`,
            animationDuration: `${1.6 + ((i * 29) % 13) / 10}s`,
          }}
        />
      ))}
    </div>
  )
}
