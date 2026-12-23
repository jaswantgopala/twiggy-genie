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
  delivery_minutes: number
}
type Restaurant = { id: string; name: string; cuisine: string }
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
const PAGE = 12

const photo = (cuisine: string) => `/food/${cuisine.toLowerCase().replace(' ', '-')}.webp`

/** The best dish of every restaurant first, then the second best, so the list has variety. */
function mix({ results }: Results) {
  return [0, 1, 2].flatMap((place) =>
    results.flatMap(({ restaurant, dishes }) =>
      dishes[place] ? [{ restaurant, dish: dishes[place] }] : [],
    ),
  )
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
  const [replacing, setReplacing] = useState('') // the dish that needs a new cart
  const { cart, saving, add, setQuantity, empty } = state

  useEffect(() => {
    call<Profile>('GET', '/api/profile').then(setProfile, () => {})
  }, [])

  useEffect(() => {
    let old = false // a slow answer must not replace a newer one
    const filters = new URLSearchParams({ query, limit: '20' })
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

  const dishes = found ? mix(found) : []
  const locked = busy || saving

  return (
    <div className="browse">
      <section className="banner">
        <div>
          <h1>What are you craving?</h1>
          {profile && (
            <p>
              {profile.city} · {DIETS[profile.diet]}
              {profile.allergens.map((name) => ` · no ${name.replace('_', ' ')}`)}
            </p>
          )}
        </div>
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
      </section>

      <div className="cuisines" role="group" aria-label="Cuisines">
        {CUISINES.filter((name) => available.includes(name)).map((name) => (
          <button
            key={name}
            aria-pressed={cuisine === name}
            onClick={() => setCuisine(cuisine === name ? '' : name)}
          >
            <img src={photo(name)} alt="" width={640} height={420} />
            {name}
          </button>
        ))}
      </div>

      <div className="heading">
        <h2>{query ? `Results for “${query}”` : cuisine || 'Safe for you'}</h2>
        {found && found.blocked_for_safety > 0 && (
          <p className="muted">{found.blocked_for_safety} unsafe dishes hidden</p>
        )}
      </div>
      {error && <p className="error">{error}</p>}
      {!found && !error && <p className="muted">Finding food for you…</p>}
      {found && dishes.length === 0 && (
        <div className="nothing">
          <p>Nothing here fits you.</p>
          {query && (
            <button disabled={busy} onClick={() => onAsk(`I want ${query}`)}>
              Ask Genie about “{query}”
            </button>
          )}
        </div>
      )}
      <ul className="dishes">
        {dishes.slice(0, shown).map(({ dish, restaurant }) => {
          const inCart = cart?.items.find((item) => item.dish_id === dish.id)?.quantity
          return (
            <li key={dish.id}>
              <DishPhoto name={dish.name} />
              <div>
                <h3>{dish.name}</h3>
                <p>
                  <b>₹{dish.price}</b>
                  <span className="muted">
                    {' '}
                    · {dish.rating}★ · {dish.delivery_minutes} min
                  </span>
                </p>
                <p className="muted">{restaurant.name}</p>
                {replacing === dish.id ? (
                  <>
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
                  </>
                ) : (
                  <div className="buy">
                    {inCart ? (
                      <Stepper
                        name={dish.name}
                        quantity={inCart}
                        disabled={locked}
                        onChange={(quantity) => setQuantity(dish.id, quantity)}
                      />
                    ) : (
                      <button
                        className="primary"
                        disabled={locked}
                        onClick={() => addDish(dish, restaurant)}
                        aria-label={`Add ${dish.name} from ${restaurant.name}`}
                      >
                        Add
                      </button>
                    )}
                  </div>
                )}
              </div>
            </li>
          )
        })}
      </ul>
      {dishes.length > shown && (
        <button className="more" onClick={() => setShown(shown + PAGE)}>
          Show more
        </button>
      )}
      {dishes.length > 0 && <p className="muted note">Photos are examples of each dish.</p>}
    </div>
  )
}
