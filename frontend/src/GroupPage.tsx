import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { call, getToken } from './api'
import { AllergenPicker, DietSelect } from './Diet'
import { DishRow } from './DishRow'
import { Rating } from './Marks'
import { Waiting } from './Waiting'
import { Stages } from './OrderCard'
import { bySize, type Dish } from './sizes'
import { STAGES } from './stages'
import { Stepper } from './Stepper'

type Restaurant = { name: string; cuisine: string; rating: number }
type Invite = { host: string; restaurant: Restaurant; is_open: boolean; joined: boolean }
type Member = {
  number: number
  name: string
  is_host: boolean
  is_you: boolean
  total: number
  items: {
    dish_id: string
    name: string
    quantity: number
    line_total: number
    problem: string | null
  }[]
}
type Group = {
  restaurant: Restaurant
  is_open: boolean
  is_host: boolean
  avoid: string[]
  members: Member[]
  total: number
  delivery_minutes: number | null
  can_order: boolean
  order: { status: string; minutes_left: number } | null
}
type Menu = { dishes: Dish[]; hidden: number }
type Preview = {
  confirmation_id: string
  address: string
  total: number
  delivery_minutes: number
  second: boolean
  limit_crossed: string | null
}
type Props = { code: string; onLeave: () => void }

const REFRESH = 4000 // milliseconds
const words = (names: string[]) => names.map((name) => name.replace('_', ' ')).join(', ')

/** What a shared link opens: first a short form to join, then the group. */
export function GroupPage({ code, onLeave }: Props) {
  // A friend without an account gets a token only for this group.
  const guestKey = `guest:${code}`
  const [token, setToken] = useState(() => localStorage.getItem(guestKey) ?? getToken())
  const [invite, setInvite] = useState<Invite>()
  const [error, setError] = useState('')

  useEffect(() => {
    call<Invite>('GET', `/api/groups/${code}/invite`, undefined, token).then(
      setInvite,
      (problem: Error) => setError(problem.message),
    )
  }, [code, token])

  function joined(guestToken?: string) {
    if (guestToken) {
      localStorage.setItem(guestKey, guestToken)
      setToken(guestToken)
    }
    setInvite((now) => now && { ...now, joined: true })
  }

  if (invite?.joined && token) return <GroupOrder code={code} token={token} onLeave={onLeave} />
  return (
    <main className="sign-in">
      <div className="sign-in-card">
        {invite?.is_open ? (
          <JoinForm code={code} token={token} invite={invite} onJoined={joined} />
        ) : (
          <>
            {error || invite ? <p>{error || 'This group order is closed.'}</p> : <Waiting />}
            {(error || invite) && <button onClick={onLeave}>Go to the home page</button>}
          </>
        )}
      </div>
      <img src="/food/dishes/veg-thali.webp" alt="" />
    </main>
  )
}

type JoinProps = {
  code: string
  token: string | null
  invite: Invite
  onJoined: (guestToken?: string) => void
}

function JoinForm({ code, token, invite, onJoined }: JoinProps) {
  const [allergens, setAllergens] = useState<string[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setError('')
    try {
      if (token) {
        await call('POST', `/api/groups/${code}/join`, form, token)
        onJoined()
      } else {
        const body = { ...form, allergens }
        onJoined((await call<{ token: string }>('POST', `/api/groups/${code}/guests`, body)).token)
      }
    } catch (problem) {
      setError((problem as Error).message)
      setBusy(false)
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      <h1>
        {invite.host} is ordering from {invite.restaurant.name}
      </h1>
      <p>Join to add your own dishes. {invite.host} places the order for everyone.</p>
      <label>
        Your name
        <input name="name" maxLength={30} autoComplete="given-name" required />
      </label>
      {token ? (
        <p className="muted">We use the diet and allergies from your profile.</p>
      ) : (
        <>
          <DietSelect />
          <AllergenPicker chosen={allergens} onChange={setAllergens} />
        </>
      )}
      <p className="muted">
        The group sees which ingredients to avoid, but not who avoids them. In a group of two, your
        friend can guess.
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        {busy ? 'One moment…' : 'Join'}
      </button>
    </form>
  )
}

function GroupOrder({ code, token, onLeave }: Props & { token: string }) {
  const [group, setGroup] = useState<Group>()
  const [menu, setMenu] = useState<Menu>()
  const [preview, setPreview] = useState<Preview>()
  const [chosen, setChosen] = useState<string[]>([]) // sizes the user picked, newest first
  const [view, setView] = useState<'menu' | 'people'>('menu') // on a phone
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [closing, setClosing] = useState(false)
  const [error, setError] = useState('')
  const path = `/api/groups/${code}`
  const status = group?.order?.status
  const finished = status === 'DELIVERED' || status === 'CANCELLED' || (group && !group.is_open && !status)
  const avoid = group && words(group.avoid)

  const refresh = useCallback(
    () => call<Group>('GET', path, undefined, token).then(setGroup),
    [path, token],
  )

  // Friends change the group too, so ask again every few seconds.
  useEffect(() => {
    if (finished || busy) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const ask = async () => {
      if (!document.hidden) {
        try {
          const fresh = await call<Group>('GET', path, undefined, token)
          if (stopped) return // our own change is newer than this answer
          setGroup(fresh)
        } catch (problem) {
          if (!stopped) setError((problem as Error).message)
        }
      }
      if (!stopped) timer = setTimeout(ask, REFRESH)
    }
    ask()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [path, token, finished, busy])

  // Someone with another allergy may have joined or left.
  useEffect(() => {
    if (avoid === undefined) return
    let old = false
    call<Menu>('GET', `${path}/menu`, undefined, token).then(
      (fresh) => !old && setMenu(fresh),
      (problem: Error) => !old && setError(problem.message),
    )
    return () => {
      old = true
    }
  }, [path, token, avoid])

  async function run(action: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (problem) {
      setError((problem as Error).message)
      setPreview(undefined)
      await refresh().catch(() => {})
    }
    setBusy(false)
  }

  const setDish = (id: string, quantity: number) =>
    run(async () => {
      setPreview(undefined)
      setGroup(await call<Group>('PUT', `${path}/items/${id}`, { quantity }, token))
    })

  const review = () =>
    run(async () => {
      setPreview(await call<Preview>('POST', `${path}/preview`, undefined, token))
      await refresh()
    })

  const order = () =>
    run(async () => {
      const body = { confirmation_id: preview!.confirmation_id }
      const reply = await call<{ second_preview: Preview | null }>('POST', `${path}/order`, body, token)
      setPreview(reply.second_preview ?? undefined)
      await refresh()
    })

  const remove = (person: Member) =>
    run(async () => {
      await call('DELETE', `${path}/members/${person.number}`, undefined, token)
      if (person.is_you) return onLeave()
      setPreview(undefined)
      await refresh()
    })

  const close = () =>
    run(async () => {
      await call('DELETE', path, undefined, token)
      onLeave()
    })

  async function share() {
    const link = `${location.origin}${location.pathname}#group=${code}`
    try {
      await navigator.clipboard.writeText(link)
      setCopied(true)
      setTimeout(() => setCopied(false), 2500)
    } catch {
      setError(`Copy this link: ${link}`)
    }
  }

  if (!group) return <main className="page">{error ? <p>{error}</p> : <Waiting />}</main>

  const me = group.members.find((person) => person.is_you)!
  const host = group.members.find((person) => person.is_host)!
  const count = (dish: Dish) => me.items.find((item) => item.dish_id === dish.id)?.quantity ?? 0
  const people = group.members.length === 1 ? 'Just you' : `${group.members.length} people`

  return (
    <div className={`group show-${view}`}>
      <div className="views">
        <button aria-pressed={view === 'menu'} onClick={() => setView('menu')}>
          Menu
        </button>
        <button aria-pressed={view === 'people'} onClick={() => setView('people')}>
          {people}, ₹{group.total}
        </button>
      </div>

      <section className="group-menu">
        <div className="restaurant">
          <h1>{group.restaurant.name}</h1>
          <span className="muted">
            <Rating value={group.restaurant.rating} /> {group.restaurant.cuisine}
          </span>
        </div>
        <p className="muted">
          {group.avoid.length > 0 && `This group avoids ${words(group.avoid)}. `}
          {!!menu?.hidden && `${menu.hidden} dishes hidden because they don’t fit.`}
        </p>
        {menu?.dishes.length === 0 && <p>No dish here fits everyone’s allergies and your diet.</p>}
        <ul className="dishes">
          {menu &&
            bySize(menu.dishes, count).map(({ name, sizes, best }) => {
              const picked = chosen.find((id) => sizes.some((dish) => dish.id === id))
              const dish = sizes.find((size) => size.id === picked) ?? best
              return (
                <DishRow
                  key={name}
                  choice={{ name, sizes, dish }}
                  from={group.restaurant.name}
                  count={count}
                  place="group"
                  disabled={busy || !group.is_open}
                  onSize={(id) => setChosen([id, ...chosen])}
                  onAdd={() => setDish(dish.id, 1)}
                  onChange={(quantity) => setDish(dish.id, quantity)}
                />
              )
            })}
        </ul>
        <img className="rest" src="/food/dishes/veg-thali.webp" alt="" />
      </section>

      <aside className="people">
        <div className="heading">
          <h2>Group order</h2>
          {group.is_open && <button onClick={share}>{copied ? 'Link copied' : 'Copy link'}</button>}
        </div>
        {group.is_open && group.members.length === 1 && (
          <p className="muted">Send the link to friends. They don’t need an account.</p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}

        {group.order && (
          <div className="card">
            <h3>
              {status === 'CANCELLED'
                ? 'This order was cancelled'
                : `Order placed, going to ${group.is_host ? 'you' : host.name}`}
            </h3>
            {status !== 'CANCELLED' && (
              <>
                <p className="muted" aria-live="polite">
                  {STAGES[status as keyof typeof STAGES]}
                  {!finished && `, about ${group.order.minutes_left} min left`}
                </p>
                <Stages status={status!} />
              </>
            )}
          </div>
        )}
        {!group.is_open && !group.order && <p>This group order is closed.</p>}

        {group.members.map((person) => (
          <section key={person.number} className="person">
            <div className="restaurant">
              <h3>
                {person.name}
                {person.is_you ? ' (you)' : person.is_host ? ' (host)' : ''}
              </h3>
              <span>
                {group.is_open && group.is_host && !person.is_you && (
                  <button
                    className="link"
                    disabled={busy}
                    onClick={() => remove(person)}
                    aria-label={`Remove ${person.name} from the group`}
                  >
                    Remove
                  </button>
                )}{' '}
                ₹{person.total}
              </span>
            </div>
            {person.items.length === 0 && <p className="muted">Nothing yet</p>}
            <ul className="items">
              {person.items.map((item) => (
                <li key={item.dish_id}>
                  <span className="name">
                    {(!person.is_you || !group.is_open) && `${item.quantity} × `}
                    {item.name}
                    {item.problem && (
                      <span className="warning">{item.problem.replace(`${item.name} `, '')}</span>
                    )}
                  </span>
                  {person.is_you && group.is_open && (
                    <Stepper
                      name={item.name}
                      quantity={item.quantity}
                      disabled={busy}
                      onChange={(quantity) => setDish(item.dish_id, quantity)}
                    />
                  )}
                  <span>₹{item.line_total}</span>
                </li>
              ))}
            </ul>
          </section>
        ))}

        <div className="group-end">
          <p className="total">
            Total ₹{group.total}
            {group.is_open && group.delivery_minutes && `, about ${group.delivery_minutes} min`}
          </p>
          {group.is_open &&
            (!group.is_host ? (
              <p className="muted">{host.name} places the order when everyone is ready.</p>
            ) : preview ? (
              <>
                <p className="muted">Deliver to {preview.address}</p>
                {preview.second && (
                  <p className="warning">
                    ₹{preview.total} is above {preview.limit_crossed}. Are you sure?
                  </p>
                )}
                <div className="actions">
                  <button className="primary" disabled={busy} onClick={order}>
                    {preview.second ? 'Yes, I’m sure' : `Yes, order for ₹${preview.total}`}
                  </button>
                  <button disabled={busy} onClick={() => setPreview(undefined)}>
                    Not yet
                  </button>
                </div>
              </>
            ) : (
              <button className="primary" disabled={busy || !group.can_order} onClick={review}>
                Review order
              </button>
            ))}
          {!group.is_open ? (
            <button onClick={onLeave}>Done</button>
          ) : closing ? (
            <div className="actions">
              <button disabled={busy} onClick={() => (group.is_host ? close() : remove(me))}>
                {group.is_host ? 'Yes, close it for everyone' : 'Yes, leave'}
              </button>
              <button onClick={() => setClosing(false)}>Stay</button>
            </div>
          ) : (
            <button className="link" onClick={() => setClosing(true)}>
              {group.is_host ? 'Close group order' : 'Leave group'}
            </button>
          )}
        </div>
      </aside>
    </div>
  )
}
