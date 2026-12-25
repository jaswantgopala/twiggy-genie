import { useCallback, useEffect, useState, type ComponentProps, type ReactNode } from 'react'
import { call, isSignedIn, signOut, wakeServer, type Profile } from './api'
import { Chat } from './Chat'
import { GroupPage } from './GroupPage'
import { StartGroup } from './StartGroup'
import { OrdersPage } from './OrdersPage'
import { ProfileForm, type Mode } from './ProfileForm'
import { Waiting } from './Waiting'

type Page = 'home' | 'group' | 'orders' | 'profile'

/** The group in a shared link. After #, so the secret code is never sent to the web page's host. */
const groupInLink = () => location.hash.match(/^#group=([\w-]+)$/)?.[1] ?? ''

function Welcome({ onDone }: { onDone: () => void }) {
  const [mode, setMode] = useState<Mode>('guest')
  const [ready, setReady] = useState(false)

  // Wake the server now, so it is ready when the form is.
  useEffect(() => {
    const done = () => setReady(true)
    wakeServer().then(done, done)
  }, [])

  const tabs: [Mode, string][] = [
    ['guest', 'Try as guest'],
    ['signup', 'Sign up'],
    ['login', 'Log in'],
  ]
  return (
    <main className="sign-in">
      <div className="sign-in-card">
        <h1>Order food by just asking</h1>
        <p>Genie checks your diet and allergies, and orders only when you say yes.</p>
        <div className="tabs">
          {tabs.map(([value, label]) => (
            <button key={value} aria-pressed={mode === value} onClick={() => setMode(value)}>
              {label}
            </button>
          ))}
        </div>
        <ProfileForm key={mode} mode={mode} onDone={onDone} />
        {!ready && <Waiting>{' '}</Waiting>}
      </div>
      <img src="/food/dishes/veg-thali.webp" alt="" />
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
  return <main className="page">{data ? show(data) : error ? <p>{error}</p> : <Waiting />}</main>
}

export default function App() {
  const [signedIn, setSignedIn] = useState(isSignedIn)
  const [group, setGroup] = useState(groupInLink)
  const [page, setPage] = useState<Page>(group ? 'group' : 'home')

  useEffect(() => {
    const follow = () => {
      setGroup(groupInLink())
      if (groupInLink()) setPage('group')
    }
    addEventListener('hashchange', follow)
    return () => removeEventListener('hashchange', follow)
  }, [])

  const openGroup = (code: string) => {
    location.hash = `group=${code}`
  }
  const leaveGroup = () => {
    location.hash = ''
    setPage('home')
  }

  const leave = useCallback(() => {
    signOut()
    setSignedIn(false)
    location.hash = ''
    setPage('home')
  }, [])

  return (
    <div className={signedIn ? 'app signed-in' : 'app'}>
      <header>
        <span className="logo">twiggy genie</span>
        {signedIn && (
          <nav>
            {(['home', 'group', 'orders', 'profile'] as Page[]).map((name) => (
              <button key={name} aria-pressed={page === name} onClick={() => setPage(name)}>
                {name}
              </button>
            ))}
            <button onClick={leave}>sign out</button>
          </nav>
        )}
      </header>
      {group && (page === 'group' || !signedIn) ? (
        <GroupPage key={group} code={group} onLeave={leaveGroup} />
      ) : !signedIn ? (
        <Welcome onDone={() => setSignedIn(true)} />
      ) : page === 'group' ? (
        <StartGroup onStart={openGroup} />
      ) : page === 'orders' ? (
        <Loaded<ComponentProps<typeof OrdersPage>['orders']>
          key="orders" // separate keys, so one page never shows the other's data
          path="/api/orders"
          show={(orders) => <OrdersPage orders={orders} onCart={() => setPage('home')} />}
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
