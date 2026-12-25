import { useState } from 'react'
import type { Order } from './api'
import { OrderAgain } from './OrderAgain'
import { OrderCard } from './OrderCard'
import { Spending } from './Spending'

type PastOrder = Order & { is_group: boolean }
type Props = { orders: PastOrder[]; onCart: () => void }

export function OrdersPage({ orders, onCart }: Props) {
  const [cancelled, setCancelled] = useState(0) // a cancelled order no longer counts as spending
  if (!orders.length) return <p>No orders yet. Ask Genie for something tasty.</p>
  return (
    <>
      <Spending key={cancelled} />
      <div className="orders">
        {orders.map((order) => (
          <OrderCard key={order.id} order={order} onCancel={() => setCancelled(cancelled + 1)}>
            {order.is_group ? (
              <p className="muted">Group order</p>
            ) : (
              <OrderAgain orderId={order.id} onCart={onCart} />
            )}
          </OrderCard>
        ))}
      </div>
    </>
  )
}
