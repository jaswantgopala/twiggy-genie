import { useEffect, useState, type FormEvent } from 'react'
import { call } from './api'

type Place = { id: string; name: string; cuisine: string; rating: number }

/** The host chooses a restaurant, and gets a link for friends. */
export function StartGroup({ onStart }: { onStart: (code: string) => void }) {
  const [places, setPlaces] = useState<Place[]>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    call<{ results: { restaurant: Place }[] }>('GET', '/api/restaurants/search?limit=20').then(
      (found) => setPlaces(found.results.map((result) => result.restaurant)),
      (problem: Error) => setError(problem.message),
    )
  }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body = Object.fromEntries(new FormData(event.currentTarget))
      onStart((await call<{ code: string }>('POST', '/api/groups', body)).code)
    } catch (problem) {
      setError((problem as Error).message)
      setBusy(false)
    }
  }

  return (
    <main className="sign-in">
      <form className="sign-in-card form" onSubmit={submit}>
        <h1>Order with friends</h1>
        <p>
          Choose a restaurant and share the link. Everyone adds their own dishes, and you place one
          order to your address.
        </p>
        <label>
          Your name
          <input name="name" maxLength={30} autoComplete="given-name" required />
        </label>
        <label>
          Restaurant
          <select name="restaurant_id" required disabled={!places}>
            {!places && <option value="">Loading…</option>}
            {places?.map((place) => (
              <option key={place.id} value={place.id}>
                {place.name}, {place.cuisine}, {place.rating}★
              </option>
            ))}
          </select>
        </label>
        <p className="muted">
          Dishes that anyone in the group is allergic to are left out. Friends see which ingredients
          the group avoids, but not who avoids them.
        </p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button className="primary" disabled={busy || !places}>
          {busy ? 'One moment…' : 'Start group order'}
        </button>
      </form>
      <img src="/food/dishes/veg-thali.webp" alt="" />
    </main>
  )
}
