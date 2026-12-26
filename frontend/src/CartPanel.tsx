import { useState } from 'react'
import { DishPhoto } from './DishPhoto'
import { Stepper } from './Stepper'
import type { CartState } from './useCart'

type Props = {
  state: CartState
  busy: boolean
  yes: string | null // the text of the Yes button, while an order is waiting for one
  onMore?: () => void // missing while the restaurant's menu is already open
  onReview: () => void
  onYes: () => void
}

/** One line with the total. It opens to show the dishes, and it is hidden while the cart is empty. */
export function CartPanel({ state, busy, yes, onMore, onReview, onYes }: Props) {
  const { cart, error, setQuantity, empty } = state
  const [open, setOpen] = useState(false)

  const items = cart?.items ?? []
  const count = items.reduce((sum, item) => sum + item.quantity, 0)
  const locked = busy || state.saving
  if (!count && !error) return null

  return (
    <section className="cart" aria-label="Your cart">
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {cart && count > 0 && (
        <>
          {open && (
            <div className="cart-items">
              <p className="muted">
                {cart.restaurant?.name}, about {cart.delivery_minutes} min
              </p>
              <ul className="items">
                {items.map((item) => (
                  <li key={item.dish_id}>
                    <DishPhoto name={item.name} />
                    <span className="name">{item.name}</span>
                    <Stepper
                      name={item.name}
                      quantity={item.quantity}
                      disabled={locked}
                      onChange={(quantity) => setQuantity(item.dish_id, quantity)}
                    />
                    <span>₹{item.line_total}</span>
                  </li>
                ))}
              </ul>
              {cart.needs_second_confirmation && (
                <p className="muted">
                  Above your usual budget or ₹2,000, so you will be asked twice.
                </p>
              )}
              <button className="link" disabled={locked} onClick={empty}>
                Empty cart
              </button>
            </div>
          )}
          {cart.problems.map((problem) => (
            <p key={problem.message} className="warning">
              {problem.message}
            </p>
          ))}
          {onMore && (
            <button className="link add-more" onClick={onMore}>
              + Add more from {cart.restaurant?.name}
            </button>
          )}
          <div className="cart-bar">
            <button className="cart-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
              {!open && (
                <span className="photos">
                  {items.slice(0, 3).map((item) => (
                    <DishPhoto key={item.dish_id} name={item.name} />
                  ))}
                </span>
              )}
              <span>
                <b aria-live="polite">
                  {count} {count === 1 ? 'item' : 'items'}, ₹{cart.total}
                </b>
                <span className="muted">{open ? 'Hide cart' : 'View cart'}</span>
              </span>
            </button>
            {!yes && (
              <button className="review" disabled={locked} onClick={onReview}>
                Review
              </button>
            )}
            {/* The first press shows the order. Only a press after that says yes to it. */}
            <button className="primary" disabled={locked} onClick={yes ? onYes : onReview}>
              {yes ?? 'Place order'}
            </button>
          </div>
        </>
      )}
    </section>
  )
}
