import { DishPhoto } from './DishPhoto'
import { Rating, VegMark } from './Marks'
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

/** One dish with its photo, size menu and Add button. */
export function DishRow({ choice, from, count, place, disabled, onSize, onAdd, onChange }: Props) {
  const { name, sizes, dish } = choice
  return (
    <li>
      <div>
        <h3>{name}</h3>
        <p className="muted">
          <VegMark kind={dish.veg_type} /> <Rating value={dish.rating} /> {SPICE[dish.spice_level]}
        </p>
        {sizes.length > 1 ? (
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
        )}
      </div>
      <div className="picture">
        <DishPhoto name={name} />
        <div className="buy">
          {count(dish) ? (
            <Stepper
              name={dish.name}
              quantity={count(dish)}
              disabled={disabled}
              onChange={onChange}
            />
          ) : (
            <button
              disabled={disabled}
              onClick={onAdd}
              aria-label={`Add ${dish.name} from ${from}`}
            >
              Add
            </button>
          )}
        </div>
      </div>
    </li>
  )
}
