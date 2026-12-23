type Props = {
  name: string
  quantity: number
  disabled: boolean
  onChange: (quantity: number) => void
}

/** The − 1 + buttons on a dish card and in the cart. */
export function Stepper({ name, quantity, disabled, onChange }: Props) {
  return (
    <span className="stepper">
      <button
        disabled={disabled}
        onClick={() => onChange(quantity - 1)}
        aria-label={quantity === 1 ? `Remove ${name}` : `One less ${name}`}
      >
        −
      </button>
      <b>{quantity}</b>
      <button
        disabled={disabled || quantity >= 20}
        onClick={() => onChange(quantity + 1)}
        aria-label={`One more ${name}`}
      >
        +
      </button>
    </span>
  )
}
