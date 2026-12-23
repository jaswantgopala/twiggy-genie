import { useState } from 'react'

/** "Aloo Paratha (Large)" shows aloo-paratha.webp. With no photo, it shows the name, never another dish. */
export function DishPhoto({ name }: { name: string }) {
  const [missing, setMissing] = useState(false)
  const dish = name.split(' (')[0]
  if (missing) return <p className="no-photo">{dish}</p>
  return (
    <img
      src={`/food/dishes/${dish.toLowerCase().replaceAll(' ', '-')}.webp`}
      alt=""
      width={600}
      height={394}
      loading="lazy"
      onError={() => setMissing(true)}
    />
  )
}
