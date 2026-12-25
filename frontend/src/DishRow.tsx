import { useState } from 'react'
import { Dialog } from './Dialog'
import { DishPhoto } from './DishPhoto'
import { Clock, Rating, VegMark } from './Marks'
import { nameAndSize, type Choice, type Dish } from './sizes'
import { Stepper } from './Stepper'

const SPICE = ['Not spicy', 'Mild', 'Mild', 'Medium', 'Hot', 'Very hot']

type Props = {
  choice: Choice
  from: string // the restaurant
  count: (dish: Dish) => number
  place: string // where the counted dishes are, such as "cart"
  disabled: boolean
  onSize: (id: string) => void
  onAdd: () => void
  onChange: (quantity: number) => void
}

/** One dish with its photo, size menu and Add button. A click on the photo shows more. */
export function DishRow({ choice, from, count, place, disabled, onSize, onAdd, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const { name, sizes, dish } = choice

  const facts = (
    <p className="muted">
      <VegMark kind={dish.veg_type} /> <Rating value={dish.rating} /> {SPICE[dish.spice_level]}
    </p>
  )
  const size =
    sizes.length > 1 ? (
      <select
        value={dish.id}
        onChange={(event) => onSize(event.target.value)}
        aria-label={`Size of ${name}`}
      >
        {sizes.map((size) => (
          <option key={size.id} value={size.id}>
            {nameAndSize(size).size}, ₹{size.price}
            {size !== dish && count(size) > 0 && ` (${count(size)} in ${place})`}
          </option>
        ))}
      </select>
    ) : (
      <p>
        {nameAndSize(dish).size}, ₹{dish.price}
      </p>
    )
  const buy = (
    <div className="buy">
      {count(dish) ? (
        <Stepper
          name={dish.name}
          quantity={count(dish)}
          disabled={disabled}
          onChange={onChange}
        />
      ) : (
        <button disabled={disabled} onClick={onAdd} aria-label={`Add ${dish.name} from ${from}`}>
          Add
        </button>
      )}
    </div>
  )

  return (
    <li>
      <div>
        <h3>{name}</h3>
        {facts}
        {size}
      </div>
      <div className="picture">
        <button className="photo" onClick={() => setOpen(true)} aria-label={`More about ${name}`}>
          <DishPhoto name={name} />
        </button>
        {buy}
      </div>
      {open && (
        <Dialog title={name} onClose={() => setOpen(false)}>
          <div className="dish-view">
            <DishPhoto name={name} />
            <p>From {from}</p>
            {facts}
            <p>
              <Clock /> About {dish.delivery_minutes} min
            </p>
            <p>
              {dish.allergens.length > 0
                ? `Contains ${dish.allergens.join(', ').replaceAll('_', ' ')}`
                : 'No listed allergens'}
            </p>
            <div className="choose">
              {size}
              {buy}
            </div>
          </div>
        </Dialog>
      )}
    </li>
  )
}
