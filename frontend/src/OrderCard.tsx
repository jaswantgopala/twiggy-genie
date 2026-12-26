import { useEffect, useState, type ReactNode } from 'react'
import { call, type Item, type Order, type Preview } from './api'
import { DishPhoto } from './DishPhoto'
import { watchOrders } from './live'
import { Clock, Confetti, Rating, Scooter } from './Marks'
import { NAMES, STAGES } from './stages'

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

export function Stages({ status }: { status: string }) {
  const reached = NAMES.indexOf(status)
  const [onItsWay] = useState(status !== 'DELIVERED') // an old order needs no scooter
  const arrived = onItsWay && status === 'DELIVERED'
  return (
    <>
      {arrived && (
        <div className="enjoy">
          Enjoy your meal! 🎉
          <Confetti />
        </div>
      )}
      {onItsWay && (
        <div className={arrived ? 'road' : 'road riding'}>
          <div style={{ left: `${((reached + 0.5) / NAMES.length) * 100}%` }}>
            <Scooter />
          </div>
        </div>
      )}
      <ol className="stages">
        {NAMES.map((name, index) => (
          <li key={name} className={index <= reached ? 'reached' : ''}>
            {STAGES[name as keyof typeof STAGES]}
          </li>
        ))}
      </ol>
    </>
  )
}

type PreviewProps = { preview: Preview; second: boolean; onYes?: () => void; onNo?: () => void }

export function PreviewCard({ preview, second, onYes, onNo }: PreviewProps) {
  const { cart } = preview
  return (
    <article className="card">
      <h3>{cart.restaurant.name}</h3>
      <p className="muted">
        <Rating value={cart.restaurant.rating} /> {cart.restaurant.cuisine} <Clock /> about{' '}
        {cart.delivery_minutes} min
      </p>
      <Items items={cart.items} total={cart.total} />
      <p className="muted">Deliver to {preview.address}</p>
      {second && (
        <p className="warning">
          ₹{cart.total} is above {cart.limit_crossed}. Are you sure?
        </p>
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

type OrderProps = {
  order: Order
  onCancel?: () => void
  children?: ReactNode // shown once the order is finished
}

export function OrderCard({ order: first, onCancel, children }: OrderProps) {
  const [order, setOrder] = useState(first)
  const [problem, setProblem] = useState('')
  const finished = order.status === 'DELIVERED' || order.status === 'CANCELLED'

  useEffect(() => {
    if (finished) return
    return watchOrders((fresh) => {
      if (fresh.id === first.id) setOrder(fresh)
    })
  }, [first.id, finished])

  async function cancel() {
    try {
      setOrder(await call<Order>('POST', `/api/orders/${order.id}/cancel`))
      onCancel?.()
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
            {!finished && `, about ${order.minutes_left} min left`}
          </p>
          <Stages status={order.status} />
        </>
      )}
      <Items items={order.items} total={order.total} />
      {problem && <p className="error">{problem}</p>}
      {order.can_cancel && <button onClick={cancel}>Cancel order</button>}
      {finished && children}
    </article>
  )
}
