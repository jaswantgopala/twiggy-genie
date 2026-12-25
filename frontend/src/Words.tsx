import { useEffect, useState, type ReactNode } from 'react'

const PACE = 25 // milliseconds for each word

/** Shows **bold** text. Everything else stays plain text, so replies cannot add HTML. */
function rich(text: string): ReactNode[] {
  return text.split('**').map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))
}

type Props = { text: string; live?: boolean; onGrow: () => void }

/** A reply. A live one appears word by word, at a steady pace because words can arrive in bursts. */
export function Words({ text, live, onGrow }: Props) {
  const [shown, setShown] = useState(() =>
    live && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : Infinity,
  )
  const words = text.split(/(?<=\s)(?=\S)/)
  const waiting = shown < words.length

  useEffect(() => {
    onGrow()
    if (!waiting) return
    const timer = setTimeout(() => setShown(shown + 1), PACE)
    return () => clearTimeout(timer)
  }, [shown, waiting, onGrow])

  return rich(words.slice(0, shown).join(''))
}
