import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { call, type Profile } from './api'
import { DishPhoto } from './DishPhoto'
import { Stepper } from './Stepper'
import type { CartState } from './useCart'

type Dish = {
  id: string
  name: string
  price: number
  rating: number
  spice_level: number
  delivery_minutes: number
}
type Restaurant = { id: string; name: string; cuisine: string; rating: number }
type Results = {
  results: { restaurant: Restaurant; dishes: Dish[] }[]
  blocked_for_safety: number
}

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
  nonveg: 'non-veg',
}
const SPICE = ['Not spicy', 'Mild', 'Mild', 'Medium', 'Hot', 'Very hot']
const PAGE = 6 // restaurants
const QUESTIONS = ['Something spicy under ₹300', 'Kuch halka sa khana hai'] // fill a short column

/** "27 min", or "27–34 min" when the dishes take different times. */
function minutes(dishes: Dish[]) {
  const times = dishes.map((dish) => dish.delivery_minutes)
  const [least, most] = [Math.min(...times), Math.max(...times)]
  return least === most ? `${least} min` : `${least}–${most} min`
}

const SIZES = ['Standard', 'Regular', 'Large', 'Special', 'Combo']

/** "Dal Makhani (Large)" is the large size of "Dal Makhani". */
function nameAndSize(dish: Dish) {
  const [, name, size] = dish.name.match(/^(.*) \((Regular|Large|Special|Combo)\)$/) ?? []
  return { name: name ?? dish.name, size: size ?? 'Standard' }
}

/** One entry for each dish, with its sizes. The list arrives best first. */
function bySize(dishes: Dish[], inCart: (dish: Dish) => number) {
  const names = [...new Set(dishes.map((dish) => nameAndSize(dish).name))]
  return names.map((name) => {
    const all = dishes.filter((dish) => nameAndSize(dish).name === name)
    // A menu can repeat a size. Show the one in the cart, or else the best rated one.
    const sizes = SIZES.flatMap((size) => {
      const same = all.filter((dish) => nameAndSize(dish).size === size)
      return same.find(inCart) ?? same[0] ?? []
    })
    return { name, sizes, best: sizes.find(inCart) ?? all.find((dish) => sizes.includes(dish))! }
  })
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

type Props = { state: CartState; busy: boolean; onAsk: (message: string) => void }

export function Browse({ state, busy, onAsk }: Props) {
  const [profile, setProfile] = useState<Profile>()
  const [text, setText] = useState('')
  const [query, setQuery] = useState('')
  const [cuisine, setCuisine] = useState('')
  const [found, setFound] = useState<Results>()
  const [available, setAvailable] = useState<string[]>([]) // cuisines with food for this user
  const [error, setError] = useState('')
  const [shown, setShown] = useState(PAGE)
  const [chosen, setChosen] = useState<string[]>([]) // sizes the user picked, newest first
  const [replacing, setReplacing] = useState('') // the dish that needs a new cart
  const [columns, setColumns] = useState(1)
  const area = useRef<HTMLDivElement>(null)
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

  useEffect(() => {
    let old = false // a slow answer must not replace a newer one
    const filters = new URLSearchParams({ query, limit: '20', all_sizes: 'true' })
    if (cuisine) filters.set('cuisine', cuisine)
    call<Results>('GET', `/api/restaurants/search?${filters}`).then(
      (fresh) => {
        if (old) return
        setFound(fresh)
        if (!query && !cuisine) setAvailable(fresh.results.map((r) => r.restaurant.cuisine))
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
  }, [query, cuisine])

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

  const restaurants = found?.results ?? []
  const locked = busy || saving
  const inCart = (dish: Dish) =>
    cart?.items.find((item) => item.dish_id === dish.id)?.quantity ?? 0

  const lists = restaurants.map(({ restaurant, dishes }) => ({
    restaurant,
    list: bySize(dishes, inCart).map(({ name, sizes, best }) => {
      const picked = chosen.find((id) => sizes.some((dish) => dish.id === id))
      return { name, sizes, dish: sizes.find((dish) => dish.id === picked) ?? best }
    }),
  }))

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

  const section = ({ restaurant, list }: (typeof lists)[number], wide = false) => (
    <section key={restaurant.id} className={wide ? 'wide' : ''}>
      <div className="restaurant">
        <h2>{restaurant.name}</h2>
        <span className="muted">
          {restaurant.rating}★, {minutes(list.map(({ dish }) => dish))}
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
            </li>
          ) : (
            <li key={name}>
              <div>
                <h3>{name}</h3>
                <p className="muted">
                  {SPICE[dish.spice_level]}, {dish.rating}★
                </p>
                {sizes.length > 1 ? (
                  <select
                    value={dish.id}
                    onChange={(event) => setChosen([event.target.value, ...chosen])}
                    aria-label={`Size of ${name}`}
                  >
                    {sizes.map((size) => (
                      <option key={size.id} value={size.id}>
                        {nameAndSize(size).size}, ₹{size.price}
                        {size !== dish && inCart(size) > 0 && ` (${inCart(size)} in cart)`}
                      </option>
                    ))}
                  </select>
                ) : (
                  <p>
                    {nameAndSize(dish).size}, ₹{dish.price}
                  </p>
                )}
              </div>
              <div className="picture">
                <DishPhoto name={name} />
                <div className="buy">
                  {inCart(dish) ? (
                    <Stepper
                      name={dish.name}
                      quantity={inCart(dish)}
                      disabled={locked}
                      onChange={(quantity) => setQuantity(dish.id, quantity)}
                    />
                  ) : (
                    <button
                      disabled={locked}
                      onClick={() => addDish(dish, restaurant)}
                      aria-label={`Add ${dish.name} from ${restaurant.name}`}
                    >
                      Add
                    </button>
                  )}
                </div>
              </div>
            </li>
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
        {['', ...CUISINES.filter((name) => available.includes(name))].map((name) => (
          <button key={name} aria-pressed={cuisine === name} onClick={() => setCuisine(name)}>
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
                {!!found?.blocked_for_safety && `. ${found.blocked_for_safety} unsafe dishes hidden.`}
              </span>
            </p>
          )}
          <form
            role="search"
            onSubmit={(event) => {
              event.preventDefault()
              setQuery(text.trim())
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

        {query && <h1>Results for “{query}”</h1>}
        {error && <p className="error">{error}</p>}
        {!found && !error && <p className="muted">Finding food for you…</p>}
        {found && restaurants.length === 0 && (
          <div className="nothing">
            <p>Nothing here fits you.</p>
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
