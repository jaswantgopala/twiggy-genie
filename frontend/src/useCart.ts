import { useEffect, useState } from 'react'
import { call, type Item } from './api'

export type Cart = {
  restaurant: { id: string; name: string } | null
  items: Item[]
  total: number
  delivery_minutes: number | null
  needs_second_confirmation: boolean
  problems: { message: string }[]
}

/** The user's cart. It loads again when `version` goes up, because Genie may have changed it. */
export function useCart(version: number, onChange: () => void) {
  const [cart, setCart] = useState<Cart>()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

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

  return {
    cart,
    saving,
    error,
    add: (dishId: string) => change('POST', '/api/cart/items', { dish_id: dishId }),
    setQuantity: (dishId: string, quantity: number) =>
      change('PUT', `/api/cart/items/${dishId}`, { quantity }),
    empty: () => change('DELETE', '/api/cart'),
  }
}

export type CartState = ReturnType<typeof useCart>
