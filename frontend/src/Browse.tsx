import { useEffect, useState } from 'react'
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
  const { cart, saving, add, setQuantity, empty } = state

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
        <div className="restaurants">
          {restaurants.slice(0, shown).map(({ restaurant, dishes }) => {
            const list = bySize(dishes, inCart).map(({ name, sizes, best }) => {
              const picked = chosen.find((id) => sizes.some((dish) => dish.id === id))
              return { name, sizes, dish: sizes.find((dish) => dish.id === picked) ?? best }
            })
            return (
              <section key={restaurant.id}>
                <div className="restaurant">
                  <h2>{restaurant.name}</h2>
                  <span className="muted">
                    {restaurant.rating}★, {minutes(list.map(({ dish }) => dish))}
                  </span>
                </div>
                <ul className="dishes">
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
                </ul>
              </section>
            )
          })}
        </div>
        {restaurants.length > shown && (
          <button className="more" onClick={() => setShown(shown + PAGE)}>
            More restaurants
          </button>
        )}
        {restaurants.length > 0 && <p className="muted note">Photos are examples of each dish.</p>}
      </div>
    </div>
  )
}
