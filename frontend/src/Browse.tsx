import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { call, type Profile } from './api'
import { DishRow } from './DishRow'
import { HiddenDishes } from './HiddenDishes'
import { Clock, Rating } from './Marks'
import { bySize, type Dish } from './sizes'
import type { CartState } from './useCart'
import { EmptyShelves, Waiting } from './Waiting'

type Restaurant = { id: string; name: string; cuisine: string; rating: number }
type Results = {
  results: { restaurant: Restaurant; dishes: Dish[] }[]
  blocked_for_safety: number
}

type Menu = { restaurant: Restaurant; dishes: (Dish & { allowed: boolean })[] }

const CUISINES = [
  'South Indian',
  'North Indian',
  'Biryani',
  'Chinese',
  'Street Food',
  'Healthy',
  'Seafood',
  'Desserts',
]
const DIETS: Record<string, string> = {
  veg: 'vegetarian',
  jain: 'Jain',
  eggetarian: 'eggetarian',
  nonveg: 'veg and non-veg',
}
const KINDS = { '': 'All', veg_only: 'Veg', nonveg_only: 'Non-veg' }
type Kind = keyof typeof KINDS
const typePhoto = (name: string) => `/food/types/${name.toLowerCase().replace(' ', '-')}.webp`
const PAGE = 6 // restaurants
const QUESTIONS = ['Something spicy under ₹300', 'Kuch halka sa khana hai'] // fill a short column

/** "27 min", or "27–34 min" when the dishes take different times. */
function minutes(dishes: Dish[]) {
  const times = dishes.map((dish) => dish.delivery_minutes)
  const [least, most] = [Math.min(...times), Math.max(...times)]
  return least === most ? `${least} min` : `${least}–${most} min`
}

/** Puts each restaurant in the shortest column, so one with few dishes leaves no gap. */
function inColumns<T extends { list: unknown[] }>(restaurants: T[], count: number) {
  const columns = Array.from({ length: count }, () => ({ height: 0, restaurants: [] as T[] }))
  for (const restaurant of restaurants) {
    const shortest = columns.reduce((a, b) => (b.height < a.height ? b : a))
    shortest.restaurants.push(restaurant)
    shortest.height += restaurant.list.length + 0.5 // the name takes about half a dish
  }
  const tallest = Math.max(...columns.map((column) => column.height))
  return columns.map((column) => ({ ...column, missing: tallest - column.height }))
}

/** Empty places at the end of a restaurant that spreads its dishes over all columns. */
const holes = (item: { list: unknown[] }, count: number) => (count - (item.list.length % count)) % count

/**
 * Chooses how many restaurants go in columns, and how many of the last ones use the full width,
 * so that the least space stays empty. It shows at least `wanted`, or a few more if that fits better.
 */
function arrange<T extends { list: unknown[] }>(restaurants: T[], wanted: number, count: number) {
  let best = { empty: Infinity, top: restaurants, wide: [] as T[] }
  for (let more = 0; more <= 4; more++) {
    const shown = restaurants.slice(0, wanted + more)
    for (let last = 0; last <= Math.min(count > 1 ? 3 : 0, shown.length); last++) {
      const top = shown.slice(0, shown.length - last)
      const wide = shown.slice(shown.length - last)
      const empty =
        inColumns(top, count).reduce((sum, column) => sum + column.missing, 0) +
        wide.reduce((sum, item) => sum + holes(item, count), 0)
      if (empty < best.empty) best = { empty, top, wide }
    }
  }
  return best
}

type Props = {
  state: CartState
  busy: boolean
  adding: boolean // show everything from the cart's restaurant first
  onAdding: (on: boolean) => void
  onAsk: (message: string) => void
}

export function Browse({ state, busy, adding, onAdding, onAsk }: Props) {
  const [profile, setProfile] = useState<Profile>()
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [cuisine, setCuisine] = useState('')
  const [kind, setKind] = useState<Kind>('') // only for someone who eats everything
  const [found, setFound] = useState<Results>()
  // Cuisines with food for this user, for each kind that has been shown.
  const [available, setAvailable] = useState<Partial<Record<Kind, string[]>>>({})
  const [error, setError] = useState('')
  const [shown, setShown] = useState(PAGE)
  const [chosen, setChosen] = useState<string[]>([]) // sizes the user picked, newest first
  const [replacing, setReplacing] = useState('') // the dish that needs a new cart
  const [columns, setColumns] = useState(1)
  const [showHidden, setShowHidden] = useState(false)
  const [menu, setMenu] = useState<Menu>() // of the restaurant in the cart
  const area = useRef<HTMLDivElement>(null)
  const menuTop = useRef<HTMLDivElement>(null)
  const { cart, saving, add, setQuantity, empty } = state

  useLayoutEffect(() => {
    const count = () => setColumns(Math.max(1, Math.floor((area.current!.clientWidth + 30) / 310)))
    count()
    const watcher = new ResizeObserver(count)
    watcher.observe(area.current!)
    return () => watcher.disconnect()
  }, [])

  useEffect(() => {
    call<Profile>('GET', '/api/profile').then(setProfile, () => {})
  }, [])

  const filters = new URLSearchParams({
    query,
    limit: '20',
    all_sizes: 'true',
    ...(cuisine && { cuisine }),
    ...(kind && { [kind]: 'true' }),
  }).toString()

  useEffect(() => {
    let old = false // a slow answer must not replace a newer one
    call<Results>('GET', `/api/restaurants/search?${filters}`).then(
      (fresh) => {
        if (old) return
        setFound(fresh)
        if (!query && !cuisine) {
          const cuisines = fresh.results.map((r) => r.restaurant.cuisine)
          setAvailable((all) => ({ ...all, [kind]: cuisines }))
        }
        setShown(PAGE)
        setError('')
      },
      (problem: Error) => {
        if (!old) setError(problem.message)
      },
    )
    return () => {
      old = true
    }
  }, [filters, query, cuisine, kind])

  const menuOf = adding ? cart?.restaurant?.id : undefined
  useEffect(() => {
    if (!menuOf) return
    let old = false
    call<Menu>('GET', `/api/restaurants/${menuOf}/menu`).then(
      (fresh) => !old && setMenu(fresh),
      (problem: Error) => !old && setError(problem.message),
    )
    return () => {
      old = true
    }
  }, [menuOf])

  // Wait for the menu: if it grows after the scroll, the browser moves the page again.
  const menuReady = !!menuOf && menu?.restaurant.id === menuOf
  useEffect(() => {
    if (menuReady) menuTop.current?.scrollIntoView({ block: 'start' })
  }, [menuReady])

  async function addDish(dish: Dish, restaurant: Restaurant) {
    // One order comes from one restaurant, so ask before emptying the cart.
    if (cart?.restaurant && cart.restaurant.id !== restaurant.id) return setReplacing(dish.id)
    await add(dish.id)
  }

  async function startNewCart(dish: Dish) {
    setReplacing('')
    await empty()
    await add(dish.id)
  }

  // The menu of the cart's restaurant is shown above the others, not among them.
  const restaurants = (found?.results ?? []).filter(({ restaurant }) => restaurant.id !== menuOf)
  const cuisines = available[kind] ?? available[''] ?? []
  const locked = busy || saving
  const inCart = (dish: Dish) =>
    cart?.items.find((item) => item.dish_id === dish.id)?.quantity ?? 0

  const withSizes = ({ restaurant, dishes }: Results['results'][number]) => ({
    restaurant,
    list: bySize(dishes, inCart).map(({ name, sizes, best }) => {
      const picked = chosen.find((id) => sizes.some((dish) => dish.id === id))
      return { name, sizes, dish: sizes.find((dish) => dish.id === picked) ?? best }
    }),
  })
  const lists = restaurants.map(withSizes)
  const more =
    menuReady && menu
      ? withSizes({
          restaurant: menu.restaurant,
          dishes: menu.dishes
            .filter((dish) => dish.allowed && (!kind || (dish.veg_type === 'veg') === (kind === 'veg_only')))
            .sort((a, b) => b.rating - a.rating),
        })
      : null

  const { top, wide } = arrange(lists, shown, columns)
  const level = top.length + wide.length

  /** Fills a place that has no dish. */
  const askGenie = (index: number) => {
    const question = QUESTIONS[index % QUESTIONS.length]
    return (
      <button className="filler" disabled={busy} onClick={() => onAsk(question)}>
        Ask Genie: “{question}”
      </button>
    )
  }

  const section = ({ restaurant, list }: ReturnType<typeof withSizes>, wide = false) => (
    <section key={restaurant.id} className={wide ? 'wide' : ''}>
      <div className="restaurant">
        <h2>{restaurant.name}</h2>
        <span className="muted">
          <Rating value={restaurant.rating} /> <Clock /> {minutes(list.map(({ dish }) => dish))}
        </span>
      </div>
      <ul className="dishes" style={wide ? { gridTemplateColumns: `repeat(${columns}, 1fr)` } : {}}>
        {list.map(({ name, sizes, dish }) =>
          replacing === dish.id ? (
            <li key={name} className="replace">
              <p>Your cart is from {cart?.restaurant?.name}.</p>
              <div className="actions">
                <button
                  className="primary"
                  disabled={locked}
                  onClick={() => startNewCart(dish)}
                >
                  Start new cart
                </button>
                <button onClick={() => setReplacing('')}>Keep it</button>
              </div>
              <button
                className="link"
                onClick={() => {
                  setReplacing('')
                  onAdding(true)
                }}
              >
                Add more from {cart?.restaurant?.name}
              </button>
            </li>
          ) : (
            <DishRow
              key={name}
              choice={{ name, sizes, dish }}
              from={restaurant.name}
              count={inCart}
              place="cart"
              disabled={locked}
              onSize={(id) => setChosen([id, ...chosen])}
              onAdd={() => addDish(dish, restaurant)}
              onChange={(quantity) => setQuantity(dish.id, quantity)}
            />
          ),
        )}
        {wide && holes({ list }, columns) > 0 && (
          <li style={{ gridColumnEnd: -1, gridColumnStart: `span ${holes({ list }, columns)}` }}>
            {askGenie(0)}
          </li>
        )}
      </ul>
    </section>
  )

  return (
    <div className="browse">
      <div className="cuisines" role="group" aria-label="Cuisines">
        {['', ...CUISINES.filter((name) => cuisines.includes(name))].map((name) => (
          <button
            key={name}
            aria-pressed={cuisine === name}
            onClick={() => {
              setCuisine(name)
              onAdding(false)
            }}
          >
            <img src={typePhoto(name || 'Everything')} alt="" width="48" height="48" />
            {name || 'Everything'}
          </button>
        ))}
      </div>

      <div className="food">
        <div className="finder">
          {profile && (
            <p>
              Delivering to <b>{profile.city}</b>
              <span className="muted">
                {DIETS[profile.diet]}
                {profile.allergens.map((name) => `, no ${name.replace('_', ' ')}`)}
                {!!found?.blocked_for_safety && (
                  <>
                    .{' '}
                    <button className="link" onClick={() => setShowHidden(true)}>
                      {found.blocked_for_safety} unsafe dishes hidden
                    </button>
                  </>
                )}
              </span>
            </p>
          )}
          {profile?.diet === 'nonveg' && (
            <div className="kinds" role="group" aria-label="Veg or non-veg">
              {(Object.keys(KINDS) as Kind[]).map((name) => (
                <button key={name} aria-pressed={kind === name} onClick={() => setKind(name)}>
                  {KINDS[name]}
                </button>
              ))}
            </div>
          )}
          <form
            role="search"
            onSubmit={(event) => {
              event.preventDefault()
              setQuery(text.trim())
              onAdding(false)
            }}
          >
            <input
              type="search"
              value={text}
              onChange={(event) => {
                setText(event.target.value)
                if (!event.target.value) setQuery('')
              }}
              maxLength={100}
              placeholder="Search food"
              aria-label="Search dishes or restaurants"
            />
            <button className="primary">Search</button>
          </form>
        </div>

        {menuOf && (
          <div className="same-cart" ref={menuTop}>
            <p>
              <b>These dishes go in the same cart.</b>
              <button className="link" onClick={() => onAdding(false)}>
                Show all restaurants
              </button>
            </p>
            {more ? section(more, true) : <Waiting />}
            {restaurants.length > 0 && <h2 className="others">Other restaurants need a new cart</h2>}
          </div>
        )}
        {query && <h1>Results for “{query}”</h1>}
        {error && <p className="error">{error}</p>}
        {!found && !error && (
          <>
            <Waiting>Finding food for you…</Waiting>
            <EmptyShelves columns={columns} />
          </>
        )}
        {showHidden && <HiddenDishes filters={filters} onClose={() => setShowHidden(false)} />}
        {found && restaurants.length === 0 && (
          <div className="nothing">
            <p>{kind ? `No ${KINDS[kind].toLowerCase()} dishes here.` : 'Nothing here fits you.'}</p>
            {kind && <button onClick={() => setKind('')}>Show all dishes</button>}
            {query && (
              <button disabled={busy} onClick={() => onAsk(`I want ${query}`)}>
                Ask Genie about “{query}”
              </button>
            )}
          </div>
        )}
        <div className="restaurants" ref={area}>
          {inColumns(top, columns).map((column, index) => (
            <div key={index}>
              {column.restaurants.map((item) => section(item))}
              {column.missing > 0 && askGenie(index)}
            </div>
          ))}
        </div>
        {wide.map((item) => section(item, true))}
        {restaurants.length > level && (
          <button className="more" onClick={() => setShown(level + PAGE)}>
            More restaurants
          </button>
        )}
        {restaurants.length > 0 && <p className="muted note">Photos are examples of each dish.</p>}
      </div>
    </div>
  )
}
