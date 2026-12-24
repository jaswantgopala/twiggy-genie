// Reads Genie's replies aloud with the browser's own voice. No sound leaves the device from here.
import type { Preview } from './api'

export const canSpeak = 'speechSynthesis' in window

export const stopSpeaking = () => {
  if (canSpeak) speechSynthesis.cancel()
}

export function speak(text: string) {
  if (!canSpeak) return
  stopSpeaking()
  const words = text
    .replace(/₹(\d+(?:,\d+)*)/g, '$1 rupees')
    .replace(/★/g, ' stars')
    .replace(/\*\*|\p{Extended_Pictographic}|\uFE0F/gu, '')
    .trim()
  const speech = new SpeechSynthesisUtterance(words)
  speech.lang = 'en-IN'
  const voices = speechSynthesis.getVoices()
  const language = (voice: SpeechSynthesisVoice) => voice.lang.replace('_', '-')
  speech.voice =
    voices.find((voice) => language(voice) === 'en-IN') ??
    voices.find((voice) => language(voice).startsWith('en')) ??
    null
  speechSynthesis.speak(speech)
}

/** The order card in one or two sentences, because a table is hard to listen to. */
export function previewInWords({ cart }: Preview, second: boolean): string {
  const items = cart.items.map((item) => `${item.quantity} ${item.name}`).join(', ')
  const question = second
    ? 'This is above your usual budget or ₹2,000. Are you sure?'
    : 'Shall I place this order?'
  return `${items}, from ${cart.restaurant.name}. Total ₹${cart.total}, in about ${cart.delivery_minutes} minutes. ${question}`
}
