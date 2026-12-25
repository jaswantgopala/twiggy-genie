import { useEffect, useState } from 'react'
import { call } from './api'

type Day = { day: string; total: number; orders: number }
type Week = {
  days: Day[]
  total: number
  orders: number
  week_before: number
  group_total: number
}

const rupees = (amount: number) => `₹${amount.toLocaleString('en-IN')}`
/** For the narrow space above a bar: "₹12.9K". The line below the chart has the exact amount. */
const short = (amount: number) =>
  amount < 10000
    ? rupees(amount)
    : `₹${amount.toLocaleString('en-IN', { notation: 'compact', maximumFractionDigits: 1 })}`
const count = (orders: number) => `${orders} ${orders === 1 ? 'order' : 'orders'}`
const date = (day: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${day}T00:00`).toLocaleDateString('en-IN', options)

/** "₹300 less than the week before" */
function comparison({ total, week_before }: Week) {
  if (!week_before) return ''
  if (total === week_before) return ', the same as the week before'
  const change = rupees(Math.abs(total - week_before))
  return `, ${change} ${total > week_before ? 'more' : 'less'} than the week before`
}

/** What the user spent in the last 7 days, with one bar for each day. */
export function Spending() {
  const [week, setWeek] = useState<Week>()
  const [picked, setPicked] = useState('')

  useEffect(() => {
    // The orders below still work without this, so a problem here stays quiet.
    call<Week>('GET', '/api/spending').then(setWeek, () => {})
  }, [])

  if (!week) return <section className="spending" aria-busy="true" />
  const most = Math.max(...week.days.map((day) => day.total))
  const day = week.days.find((day) => day.day === picked)

  return (
    <section className="spending" aria-label="Food spending">
      <p className="muted">Spent in the last 7 days</p>
      <p className="amount">{rupees(week.total)}</p>
      <p className="muted">
        {count(week.orders)}
        {comparison(week)}
      </p>
      {week.total > 0 && (
        <>
          <ol className="bars" onMouseLeave={() => setPicked('')}>
            {week.days.map(({ day, total, orders }, index) => (
              <li key={day}>
                <button
                  className={picked === day ? 'picked' : ''}
                  onMouseEnter={() => setPicked(day)}
                  onFocus={() => setPicked(day)}
                  onBlur={() => setPicked('')}
                  onClick={() => setPicked(day)}
                  aria-label={`${date(day, { weekday: 'long', day: 'numeric', month: 'long' })}: ${rupees(total)}, ${count(orders)}`}
                >
                  <span className="space">
                    {total > 0 && <span>{short(total)}</span>}
                    <span className="bar" style={{ height: `${(total / most) * 90}px` }} />
                  </span>
                  <span className="muted">
                    {index === week.days.length - 1 ? 'Today' : date(day, { weekday: 'short' })}
                  </span>
                </button>
              </li>
            ))}
          </ol>
          <p className="muted">
            {day
              ? `${date(day.day, { weekday: 'long', day: 'numeric', month: 'long' })}: ${
                  day.orders ? `${rupees(day.total)}, ${count(day.orders)}` : 'no orders'
                }`
              : week.group_total
                ? `Includes ${rupees(week.group_total)} of group orders, for everyone’s food.`
                : 'Cancelled orders are not counted.'}
          </p>
        </>
      )}
    </section>
  )
}
