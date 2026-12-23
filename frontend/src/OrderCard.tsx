import { useEffect, useState } from 'react'
import { call, type Item, type Order, type Preview } from './api'
import { DishPhoto } from './DishPhoto'

const STAGES = {
  PLACED: 'Placed',
  ACCEPTED: 'Accepted',
  PREPARING: 'Preparing',
  OUT_FOR_DELIVERY: 'On the way',
  DELIVERED: 'Delivered',
}
const NAMES = Object.keys(STAGES)

function Items({ items, total }: { items: Item[]; total: number }) {
  return (
    <ul className="items">
      {items.map((item) => (
        <li key={item.dish_id}>
          <DishPhoto name={item.name} />
          <span className="name">
            {item.quantity} × {item.name}
          </span>
          <span>₹{item.line_total}</span>
        </li>
      ))}
      <li className="total">
        <span>Total</span>
        <span>₹{total}</span>
      </li>
    </ul>
  )
}

type PreviewProps = { preview: Preview; second: boolean; onYes?: () => void; onNo?: () => void }

export function PreviewCard({ preview, second, onYes, onNo }: PreviewProps) {
  const { cart } = preview
  return (
    <article className="card">
      <h3>{cart.restaurant.name}</h3>
      <p className="muted">
        {cart.restaurant.cuisine} · {cart.restaurant.rating}★ · about {cart.delivery_minutes} min
      </p>
      <Items items={cart.items} total={cart.total} />
      <p className="muted">Deliver to {preview.address}</p>
      {second && (
        <p className="warning">This is above your usual budget or ₹2,000. Are you sure?</p>
      )}
      {onYes && (
        <div className="actions">
          <button className="primary" onClick={onYes}>
            {second ? 'Yes, I’m sure' : 'Yes, place order'}
          </button>
          <button onClick={onNo}>Change it</button>
        </div>
      )}
    </article>
  )
}

export function OrderCard({ order: first }: { order: Order }) {
  const [order, setOrder] = useState(first)
  const [problem, setProblem] = useState('')
  const finished = order.status === 'DELIVERED' || order.status === 'CANCELLED'
  const reached = NAMES.indexOf(order.status)

  useEffect(() => {
    if (finished) return
    const timer = setInterval(() => {
      // A missed update does not matter: the next one comes in 5 seconds.
      call<Order>('GET', `/api/orders/${first.id}`).then(setOrder, () => {})
    }, 5000)
    return () => clearInterval(timer)
  }, [first.id, finished])

  async function cancel() {
    try {
      setOrder(await call<Order>('POST', `/api/orders/${order.id}/cancel`))
    } catch (error) {
      setProblem((error as Error).message)
    }
  }

  return (
    <article className="card">
      <h3>{order.restaurant_name}</h3>
      {order.status === 'CANCELLED' ? (
        <p className="warning">Cancelled</p>
      ) : (
        <>
          <p className="muted" aria-live="polite">
            {STAGES[order.status as keyof typeof STAGES]}
            {!finished && ` · about ${order.minutes_left} min left`}
          </p>
          <ol className="stages">
            {NAMES.map((name, index) => (
              <li key={name} className={index <= reached ? 'reached' : ''}>
                {STAGES[name as keyof typeof STAGES]}
              </li>
            ))}
          </ol>
        </>
      )}
      <Items items={order.items} total={order.total} />
      {problem && <p className="error">{problem}</p>}
      {order.can_cancel && <button onClick={cancel}>Cancel order</button>}
    </article>
  )
}
