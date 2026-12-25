import { useEffect, useState } from 'react'

/** Says what is loading. The free server sleeps when nobody uses it, so a long wait is explained. */
export function Waiting({ children = 'Loading…' }: { children?: string }) {
  const [long, setLong] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), 2500)
    return () => clearTimeout(timer)
  }, [])
  return (
    <p className="muted" role="status">
      {long ? 'Waking up the kitchen… The first visit can take about 30 seconds.' : children}
    </p>
  )
}

/** Grey shapes where the dishes will be. */
export function EmptyShelves({ columns }: { columns: number }) {
  return (
    <div className="restaurants shelves" aria-hidden="true">
      {Array.from({ length: columns }, (_, column) => (
        <div key={column}>
          {[0, 1, 2, 3].map((dish) => (
            <div key={dish} className="shelf">
              <span />
              <span />
              <span />
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}
