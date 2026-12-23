import { useEffect, useState } from 'react'
import { call, type Item } from './api'

type Cart = {
  restaurant: { name: string } | null
  items: Item[]
  total: number
  delivery_minutes: number | null
  needs_second_confirmation: boolean
  problems: { message: string }[]
}

type Props = {
  version: number // goes up when Genie may have changed the cart
  busy: boolean
  onChange: () => void
  onReview: () => void
}

export function CartPanel({ version, busy, onChange, onReview }: Props) {
  const [cart, setCart] = useState<Cart>()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  // Open beside the chat on a computer, and folded above it on a phone.
  const [open, setOpen] = useState(() => window.matchMedia('(min-width: 1000px)').matches)

  useEffect(() => {
    let old = false // a slow answer must not replace a newer one
    call<Cart>('GET', '/api/cart').then(
      (fresh) => {
        if (old) return
        setCart(fresh)
        setError('')
      },
      () => {}, // the chat already shows connection problems
    )
    return () => {
      old = true
    }
  }, [version])

  async function change(method: string, path: string, body?: unknown) {
    setSaving(true)
    setError('')
    try {
      setCart(await call<Cart>(method, path, body))
      onChange()
    } catch (problem) {
      setError((problem as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const setQuantity = (item: Item, quantity: number) =>
    change('PUT', `/api/cart/items/${item.dish_id}`, { quantity })

  const items = cart?.items ?? []
  const count = items.reduce((sum, item) => sum + item.quantity, 0)
  const locked = busy || saving

  return (
    <details
      className="cart"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
      aria-label="Your cart"
    >
      <summary>
        <b>Cart</b>
        <span aria-live="polite">{count ? `${count} · ₹${cart!.total}` : 'Empty'}</span>
      </summary>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {count === 0 ? (
        <p className="muted">Dishes appear here when Genie adds them.</p>
      ) : (
        <>
          <p className="muted">
            {cart!.restaurant?.name} · about {cart!.delivery_minutes} min
          </p>
          <ul className="items">
            {items.map((item) => (
              <li key={item.dish_id}>
                <span>
                  {item.name}
                  <span className="quantity">
                    <button
                      disabled={locked}
                      onClick={() => setQuantity(item, item.quantity - 1)}
                      aria-label={item.quantity === 1 ? `Remove ${item.name}` : `One less ${item.name}`}
                    >
                      −
                    </button>
                    {item.quantity}
                    <button
                      disabled={locked || item.quantity >= 20}
                      onClick={() => setQuantity(item, item.quantity + 1)}
                      aria-label={`One more ${item.name}`}
                    >
                      +
                    </button>
                  </span>
                </span>
                <span>₹{item.line_total}</span>
              </li>
            ))}
            <li className="total">
              <span>Total</span>
              <span>₹{cart!.total}</span>
            </li>
          </ul>
          {cart!.problems.map((problem) => (
            <p key={problem.message} className="warning">
              {problem.message}
            </p>
          ))}
          {cart!.needs_second_confirmation && (
            <p className="muted">Above your usual budget or ₹2,000, so you will be asked twice.</p>
          )}
          <div className="actions">
            <button className="primary" disabled={locked} onClick={onReview}>
              Review order
            </button>
            <button disabled={locked} onClick={() => change('DELETE', '/api/cart')}>
              Empty cart
            </button>
          </div>
        </>
      )}
    </details>
  )
}