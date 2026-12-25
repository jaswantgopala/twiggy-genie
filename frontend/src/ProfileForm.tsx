import { useState, type FormEvent } from 'react'
import { call, saveToken, type Profile } from './api'
import { AllergenPicker, DietSelect } from './Diet'

const CITIES = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune']

export type Mode = 'guest' | 'signup' | 'login' | 'edit'
const ACTIONS: Record<Mode, { path: string; button: string }> = {
  guest: { path: '/api/eval/token', button: 'Start ordering' },
  signup: { path: '/api/auth/signup', button: 'Create account' },
  login: { path: '/api/auth/login', button: 'Log in' },
  edit: { path: '/api/profile', button: 'Save changes' },
}

type Props = { mode: Mode; profile?: Profile; onDone: () => void }

export function ProfileForm({ mode, profile, onDone }: Props) {
  const [allergens, setAllergens] = useState(profile?.allergens ?? [])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const hasAccount = mode === 'signup' || mode === 'login'

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = Object.fromEntries(new FormData(event.currentTarget))
    const body =
      mode === 'login' ? form : { ...form, allergens, budget: Number(form.budget) || null }
    setBusy(true)
    setError('')
    try {
      const { path } = ACTIONS[mode]
      const reply = await call<{ token?: string }>(mode === 'edit' ? 'PUT' : 'POST', path, body)
      if (reply.token) saveToken(reply.token)
      onDone()
    } catch (problem) {
      setError((problem as Error).message)
      setBusy(false)
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      {hasAccount && (
        <>
          <label>
            Email
            <input name="email" type="email" autoComplete="email" required />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              minLength={mode === 'signup' ? 8 : undefined}
              autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
              required
            />
          </label>
        </>
      )}
      {mode !== 'login' && (
        <>
          <div className="pair">
            <DietSelect first={profile?.diet} />
            <label>
              City
              <select name="city" defaultValue={profile?.city ?? 'Bengaluru'}>
                {CITIES.map((city) => (
                  <option key={city}>{city}</option>
                ))}
              </select>
            </label>
          </div>
          <AllergenPicker chosen={allergens} onChange={setAllergens} />
          {mode !== 'guest' && (
            <label>
              Delivery address
              <input
                name="address"
                defaultValue={profile?.address}
                minLength={3}
                maxLength={300}
                autoComplete="street-address"
                required
              />
            </label>
          )}
          <label>
            Usual budget in ₹ (optional)
            <input
              name="budget"
              type="number"
              min={1}
              max={100000}
              placeholder="500"
              defaultValue={profile?.budget ?? ''}
            />
          </label>
        </>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={busy}>
        {busy ? 'One moment…' : ACTIONS[mode].button}
      </button>
    </form>
  )
}