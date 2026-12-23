import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { call, isSignedIn, signOut, type Order, type Profile } from './api'
import { Chat } from './Chat'
import { OrderCard } from './OrderCard'
import { ProfileForm, type Mode } from './ProfileForm'

type Page = 'home' | 'orders' | 'profile'

function Lamp() {
  return (
    <svg viewBox="0 0 64 40" width="40" height="25" aria-hidden="true">
      <path d="M12 26h36c6 0 9-4 11-11-6 4-11 4-15 3-3-6-9-9-15-9s-11 3-13 8C9 17 4 14 1 9c1 11 5 16 11 17z" fill="#ffc94a" />
      <path d="M21 10a8 5 0 0 1 16 0zM20 28h20l6 9H14z" fill="#e59a17" />
      <circle cx="29" cy="4" r="3" fill="#e59a17" />
    </svg>
  )
}

function Welcome({ onDone }: { onDone: () => void }) {
  const [mode, setMode] = useState<Mode>('guest')
  const tabs: [Mode, string][] = [
    ['guest', 'Try as guest'],
    ['signup', 'Sign up'],
    ['login', 'Log in'],
  ]
  return (
    <main className="sign-in">
      <div className="pitch">
        <h1>Order food by just asking.</h1>
        <p>Genie finds it, checks it against your diet and allergies, and orders when you say yes.</p>
      </div>
      <div className="sign-in-card">
        <div className="tabs">
          {tabs.map(([value, label]) => (
            <button key={value} aria-pressed={mode === value} onClick={() => setMode(value)}>
              {label}
            </button>
          ))}
        </div>
        <ProfileForm key={mode} mode={mode} onDone={onDone} />
      </div>
    </main>
  )
}

/** Loads data for a page, then shows it. */
function Loaded<T>({ path, show }: { path: string; show: (data: T) => ReactNode }) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  useEffect(() => {
    call<T>('GET', path).then(setData, (problem: Error) => setError(problem.message))
  }, [path])
  return <main className="page">{data ? show(data) : <p>{error || 'Loading…'}</p>}</main>
}

export default function App() {
  const [signedIn, setSignedIn] = useState(isSignedIn)
  const [page, setPage] = useState<Page>('home')

  const leave = useCallback(() => {
    signOut()
    setSignedIn(false)
    setPage('home')
  }, [])

  return (
    <div className={signedIn ? 'app signed-in' : 'app'}>
      <header>
        <span className="logo">
          <Lamp />
          Twiggy Genie
        </span>
        {signedIn && (
          <nav>
            {(['home', 'orders', 'profile'] as Page[]).map((name) => (
              <button key={name} aria-pressed={page === name} onClick={() => setPage(name)}>
                {name}
              </button>
            ))}
            <button onClick={leave}>sign out</button>
          </nav>
        )}
      </header>
      {!signedIn ? (
        <Welcome onDone={() => setSignedIn(true)} />
      ) : page === 'orders' ? (
        <Loaded<Order[]>
          key="orders" // separate keys, so one page never shows the other's data
          path="/api/orders"
          show={(orders) =>
            orders.length ? (
              orders.map((order) => <OrderCard key={order.id} order={order} />)
            ) : (
              <p>No orders yet. Ask Genie for something tasty.</p>
            )
          }
        />
      ) : page === 'profile' ? (
        <Loaded<Profile>
          key="profile"
          path="/api/profile"
          show={(profile) => (
            <ProfileForm mode="edit" profile={profile} onDone={() => setPage('home')} />
          )}
        />
      ) : (
        <Chat onSignedOut={leave} />
      )}
    </div>
  )
}
