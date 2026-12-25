// The dataset stores each size of a dish as its own dish. These join them again.
export type Dish = {
  id: string
  name: string
  price: number
  rating: number
  veg_type: string
  allergens: string[]
  spice_level: number
  delivery_minutes: number
}

export type Choice = { name: string; sizes: Dish[]; dish: Dish }

const SIZES = ['Standard', 'Regular', 'Large', 'Special', 'Combo']

/** "Dal Makhani (Large)" is the large size of "Dal Makhani". */
export function nameAndSize(dish: Dish) {
  const [, name, size] = dish.name.match(/^(.*) \((Regular|Large|Special|Combo)\)$/) ?? []
  return { name: name ?? dish.name, size: size ?? 'Standard' }
}

/** One entry for each dish, with its sizes. The list arrives best first. */
export function bySize(dishes: Dish[], inCart: (dish: Dish) => number) {
  const names = [...new Set(dishes.map((dish) => nameAndSize(dish).name))]
  return names.map((name) => {
    const all = dishes.filter((dish) => nameAndSize(dish).name === name)
    // A menu can repeat a size. Show the one in the cart, or else the best rated one.
    const sizes = SIZES.flatMap((size) => {
      const same = all.filter((dish) => nameAndSize(dish).size === size)
      return same.find(inCart) ?? same[0] ?? []
    })
    return { name, sizes, best: sizes.find(inCart) ?? all.find((dish) => sizes.includes(dish))! }
  })
}
