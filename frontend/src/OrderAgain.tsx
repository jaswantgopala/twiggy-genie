import { useState } from 'react'
import { call } from './api'
import type { Cart } from './useCart'

type Props = { orderId: string; onCart: () => void }

/** Puts an old order back in the cart. Nothing is ordered until the user reviews it and says yes. */
export function OrderAgain({ orderId, onCart }: Props) {
  const [current, setCurrent] = useState('') // the restaurant of a cart that would be replaced
  const [leftOut, setLeftOut] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function fill(replace: boolean) {
    setBusy(true)
    setError('')
    try {
      if (!replace) {
        const cart = await call<Cart>('GET', '/api/cart')
        if (cart.restaurant) {
          setCurrent(cart.restaurant.name)
          return setBusy(false)
        }
      }
      const path = `/api/orders/${orderId}/again`
      const { left_out } = await call<{ left_out: string[] }>('POST', path, { replace })
      if (!left_out.length) return onCart()
      setLeftOut(left_out)
    } catch (problem) {
      setError((problem as Error).message)
    }
    setCurrent('')
    setBusy(false)
  }

  if (leftOut.length)
    return (
      <>
        <p>
          In your cart, but without {leftOut.join(', ')}. That does not fit your diet or allergies
          now.
        </p>
        <button className="primary" onClick={onCart}>
          See cart
        </button>
      </>
    )
  if (current)
    return (
      <>
        <p>Your cart has dishes from {current}.</p>
        <div className="actions">
          <button className="primary" disabled={busy} onClick={() => fill(true)}>
            Replace them
          </button>
          <button disabled={busy} onClick={() => setCurrent('')}>
            Keep my cart
          </button>
        </div>
      </>
    )
  return (
    <>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button disabled={busy} onClick={() => fill(false)}>
        Order again
      </button>
    </>
  )
}
