import { useEffect, useState } from 'react'
import { call } from './api'
import { Dialog } from './Dialog'
import { DishPhoto } from './DishPhoto'
import { VegMark } from './Marks'

type Hidden = { name: string; veg_type: string; reasons: string[]; count: number }
type Props = { filters: string; onClose: () => void }

/** The dishes that the food list left out for safety, and why. */
export function HiddenDishes({ filters, onClose }: Props) {
  const [dishes, setDishes] = useState<Hidden[]>()
  const [error, setError] = useState('')
  useEffect(() => {
    call<Hidden[]>('GET', `/api/restaurants/hidden?${filters}`).then(setDishes, (problem: Error) =>
      setError(problem.message),
    )
  }, [filters])
  return (
    <Dialog title="Hidden to keep you safe" onClose={onClose}>
      <p className="muted">These do not fit your profile, so Genie cannot order them either.</p>
      {error && <p className="error">{error}</p>}
      {!dishes && !error && <p>Loading…</p>}
      <ul className="items">
        {dishes?.map((dish) => (
          <li key={dish.name + dish.reasons}>
            <DishPhoto name={dish.name} />
            <span className="name">
              <VegMark kind={dish.veg_type} /> {dish.name}
              <span className="reason">{dish.reasons.join(', ')}</span>
            </span>
            <span className="muted">
              {dish.count} {dish.count === 1 ? 'dish' : 'dishes'}
            </span>
          </li>
        ))}
      </ul>
    </Dialog>
  )
}
