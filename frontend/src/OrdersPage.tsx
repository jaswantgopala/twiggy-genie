import { useState } from 'react'
import type { Order } from './api'
import { OrderCard } from './OrderCard'
import { Spending } from './Spending'

export function OrdersPage({ orders }: { orders: Order[] }) {
  const [cancelled, setCancelled] = useState(0) // a cancelled order no longer counts as spending
  if (!orders.length) return <p>No orders yet. Ask Genie for something tasty.</p>
  return (
    <>
      <Spending key={cancelled} />
      <div className="orders">
        {orders.map((order) => (
          <OrderCard key={order.id} order={order} onCancel={() => setCancelled(cancelled + 1)} />
        ))}
      </div>
    </>
  )
}
