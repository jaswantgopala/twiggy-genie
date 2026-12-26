import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { call, chat, SignedOut, type Ideas, type Order, type Preview, type ToolStep } from './api'
import { Browse } from './Browse'
import { CartPanel } from './CartPanel'
import { DishPhoto } from './DishPhoto'
import { Lamp, Scooter } from './Marks'
import { OrderCard, PreviewCard } from './OrderCard'
import { useCart } from './useCart'
import { canSpeak, previewInWords, speak, stopSpeaking } from './voice'
import { Words } from './Words'

type Message = {
  role: 'user' | 'assistant'
  text: string
  steps?: ToolStep[]
  preview?: Preview | null
  order?: Order | null
  needsYes?: boolean
  second?: boolean
  cost?: string
  live?: boolean // answered just now, so its words appear one by one
}

// With the dish whose photo is shown beside it.
const IDEAS = [
  ['Something spicy under ₹300', 'Chilli Paneer'],
  ['Kuch halka sa khana hai', 'Sprouts Chaat'],
  ['Where is my order?', ''],
]
const voiceIsOn = () => localStorage.getItem('aloud') === 'yes'

const STEP_NAMES: Record<string, string> = {
  search_restaurants: 'Search restaurants',
  get_menu: 'Read the menu',
  add_to_cart: 'Add to cart',
  update_cart_item: 'Change the cart',
  clear_cart: 'Clear the cart',
  view_cart: 'Check the cart',
  preview_order: 'Prepare the order',
  place_order: 'Confirm the order',
  track_order: 'Track the order',
  cancel_order: 'Cancel the order',
}

function Steps({ steps, cost }: { steps: ToolStep[]; cost?: string }) {
  return (
    <details className="steps">
      <summary>
        {steps.at(-1)!.ok ? '✓' : '✕'} {STEP_NAMES[steps.at(-1)!.name] ?? steps.at(-1)!.name}
        {steps.length > 1 && ` · ${steps.length} steps`}
      </summary>
      <ol>
        {steps.map((step, i) => (
          <li key={i}>
            {step.name} {step.ok ? 'ok' : 'refused'} <code>{JSON.stringify(step.arguments)}</code>
          </li>
        ))}
      </ol>
      {cost && <p>{cost}</p>}
    </details>
  )
}

// Speech recognition exists in Chrome, Edge and Safari but not in TypeScript's types.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const Speech = (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition

function Microphone() {
  return (
    <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true">
      <rect x="7.5" y="2.5" width="5" height="9" rx="2.5" />
      <path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5" />
    </svg>
  )
}

export function Chat({ onSignedOut }: { onSignedOut: () => void }) {
  const [messages, setMessages] = useState<Message[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [listening, setListening] = useState(false)
  const [cartVersion, setCartVersion] = useState(0)
  const sending = useRef(false) // changes at once, unlike `busy`, so a double click sends one message
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const [view, setView] = useState<'food' | 'genie'>('food') // a phone shows one at a time
  const cart = useCart(cartVersion, forgetPreview)
  const [adding, setAdding] = useState(false) // more dishes from the restaurant in the cart
  if (adding && cart.cart && !cart.cart.restaurant) setAdding(false) // the cart was emptied
  const [ideas, setIdeas] = useState<Ideas>()
  const [aloud, setAloud] = useState(voiceIsOn)
  const empty = messages.length === 0
  const waiting = messages.at(-1)?.needsYes ? messages.at(-1) : undefined

  // Loaded for every new chat, because the usual dish and the time of day change.
  useEffect(() => {
    if (empty) call<Ideas>('GET', '/api/ideas').then(setIdeas, () => {})
  }, [empty])

  useEffect(() => stopSpeaking, []) // no voice after leaving this page

  useEffect(() => {
    call<Message[]>('GET', '/api/chat').then(setMessages, (problem) => {
      if (problem instanceof SignedOut) onSignedOut()
    })
  }, [onSignedOut])

  const toEnd = useCallback(() => {
    list.current?.scrollTo({ top: empty ? 0 : list.current.scrollHeight })
  }, [empty])

  // Keep the newest message in sight: the Yes button appears last, and the cart can take some room.
  useEffect(() => {
    toEnd()
    const watcher = new ResizeObserver(toEnd)
    watcher.observe(list.current!)
    return () => watcher.disconnect()
  }, [messages, view, busy, toEnd])

  function updateLast(change: (last: Message) => Partial<Message>) {
    setMessages((all) => [...all.slice(0, -1), { ...all.at(-1)!, ...change(all.at(-1)!) }])
  }

  async function say(message: string, review = false) {
    if (sending.current || !message.trim()) return
    sending.current = true
    // The server asks a second time only when the first yes was not enough.
    const answeredPreview = messages.at(-1)?.needsYes ?? false
    stopSpeaking()
    setView('genie')
    setBusy(true)
    setText('')
    setMessages((all) => [
      ...all.map((m) => ({ ...m, needsYes: false })),
      { role: 'user', text: message },
      { role: 'assistant', text: '', live: true },
    ])
    let usedPlaceOrder = false
    try {
      await chat(message, review, (event) => {
        if (event.type === 'tool') {
          usedPlaceOrder ||= event.name === 'place_order'
          setCartVersion((version) => version + 1)
          updateLast((last) => ({ text: '', steps: [...(last.steps ?? []), event] }))
        } else if (event.type === 'words') {
          updateLast(() => ({ text: event.text }))
        } else if (event.type === 'reply') {
          const second = answeredPreview && usedPlaceOrder && event.needs_yes
          updateLast(() => ({
            text: event.text,
            preview: event.preview,
            order: event.order,
            needsYes: event.needs_yes,
            second,
          }))
          // Asked again here: the voice may be switched off, or the page left, while Genie thinks.
          if (voiceIsOn() && list.current)
            speak(event.preview ? previewInWords(event.preview, second) : event.text)
        } else if (event.type === 'done') {
          updateLast(() => ({ cost: `${event.model_calls} AI requests, ${event.seconds} seconds` }))
        } else {
          updateLast(() => ({ text: event.text }))
        }
      })
    } catch (problem) {
      if (problem instanceof SignedOut) return onSignedOut()
      updateLast(() => ({ text: (problem as Error).message }))
    } finally {
      sending.current = false
      setBusy(false)
      input.current?.focus()
    }
  }

  /** The cart changed, so the preview above it is out of date and its Yes button must go. */
  function forgetPreview() {
    setMessages((all) => all.map((m) => ({ ...m, needsYes: false })))
  }

  function switchVoice() {
    localStorage.setItem('aloud', aloud ? 'no' : 'yes')
    setAloud(!aloud)
    // Speaking right after a tap also gives phones permission to speak later.
    if (aloud) stopSpeaking()
    else speak('Voice is on.')
  }

  function listen() {
    stopSpeaking() // or the microphone would hear Genie
    const speech = new Speech()
    speech.lang = 'en-IN'
    speech.onresult = (event: { results: { transcript: string }[][] }) =>
      // Put the words in the box, so the user can check them before sending.
      setText(event.results[0][0].transcript)
    speech.onend = () => setListening(false)
    setListening(true)
    speech.start()
  }

  async function startAgain() {
    stopSpeaking()
    await call('DELETE', '/api/chat')
    setMessages([])
  }

  return (
    <div className={`home show-${view}`}>
      <div className="views">
        <button aria-pressed={view === 'food'} onClick={() => setView('food')}>
          Food
        </button>
        <button aria-pressed={view === 'genie'} onClick={() => setView('genie')}>
          Ask Genie
        </button>
      </div>
      <Browse state={cart} busy={busy} adding={adding} onAdding={setAdding} onAsk={say} />
      <section className="chat" aria-label="Genie">
        <div className="heading">
          <h2>Ask Genie</h2>
          <div className="chat-tools">
            {canSpeak && (
              <button className="link" onClick={switchVoice}>
                {aloud ? 'Voice on' : 'Voice off'}
              </button>
            )}
            {!empty && (
              <button className="link" onClick={startAgain} disabled={busy}>
                New chat
              </button>
            )}
          </div>
        </div>
        <div className="messages" ref={list}>
          {empty && (
            <section className="welcome">
              <div className="hello">
                <Lamp />
                <p>Say what you want, any way you like. Nothing is ordered until you say yes.</p>
              </div>
              <div className="ideas">
                {ideas?.usual && (
                  <button
                    className="chip usual"
                    onClick={() =>
                      say(`My usual, please: ${ideas.usual!.name} from ${ideas.usual!.restaurant_name}`)
                    }
                  >
                    <DishPhoto name={ideas.usual.name} />
                    <span>
                      {ideas.usual.times > 1 ? 'Your usual' : 'Order again'}: {ideas.usual.name}{' '}
                      from {ideas.usual.restaurant_name}
                    </span>
                  </button>
                )}
                {ideas?.dishes.map((dish) => (
                  <button
                    key={dish}
                    className="chip"
                    onClick={() => say(`${dish} for ${ideas.meal}`)}
                  >
                    <DishPhoto name={dish} />
                    {dish} for {ideas.meal}
                  </button>
                ))}
                {IDEAS.map(([idea, dish]) => (
                  <button key={idea} className="chip" onClick={() => say(idea)}>
                    {dish ? <DishPhoto name={dish} /> : <Scooter />}
                    {idea}
                  </button>
                ))}
              </div>
            </section>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`message ${m.role}`}>
              {m.role === 'assistant' && <Lamp />}
              {m.steps && <Steps steps={m.steps} cost={m.cost} />}
              {m.preview ? (
                <PreviewCard
                  preview={m.preview}
                  second={m.second ?? false}
                  onYes={m.needsYes && !busy ? () => say('yes') : undefined}
                  onNo={() => input.current?.focus()}
                />
              ) : (
                <p className="bubble">
                  {m.text ? (
                    <Words text={m.text} live={m.live} onGrow={toEnd} />
                  ) : (
                    <span className="thinking">Genie is thinking…</span>
                  )}
                </p>
              )}
              {m.order && <OrderCard order={m.order} />}
            </div>
          ))}
        </div>
        <form
          className="composer"
          onSubmit={(event: FormEvent) => {
            event.preventDefault()
            say(text)
          }}
        >
          <input
            ref={input}
            value={text}
            onChange={(event) => setText(event.target.value)}
            maxLength={1000}
            placeholder="What would you like?"
            aria-label="Message"
            autoFocus
          />
          {Speech && (
            <button type="button" onClick={listen} disabled={listening || busy} aria-label="Speak">
              {listening ? '…' : <Microphone />}
            </button>
          )}
          <button className="primary" disabled={busy || !text.trim()}>
            Send
          </button>
        </form>
      </section>
      <CartPanel
        state={cart}
        busy={busy}
        yes={waiting ? (waiting.second ? 'Yes, I’m sure' : 'Yes, place order') : null}
        onMore={
          adding && view === 'food'
            ? undefined
            : () => {
                setAdding(true)
                setView('food')
              }
        }
        onReview={() => say('Review my order', true)}
        onYes={() => say('yes')}
      />
    </div>
  )
}
