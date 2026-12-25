/* The diet and allergy questions, for a profile and for a friend joining a group order. */
const DIETS = {
  veg: 'Vegetarian',
  jain: 'Jain',
  eggetarian: 'Eggetarian',
  nonveg: 'Everything',
}
const ALLERGENS = ['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish', 'fish']

export function DietSelect({ first }: { first?: string }) {
  return (
    <label>
      Diet
      <select name="diet" defaultValue={first ?? 'veg'}>
        {Object.entries(DIETS).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
    </label>
  )
}

type Props = { chosen: string[]; onChange: (allergens: string[]) => void }

export function AllergenPicker({ chosen, onChange }: Props) {
  const toggle = (name: string) =>
    onChange(chosen.includes(name) ? chosen.filter((a) => a !== name) : [...chosen, name])
  return (
    <fieldset>
      <legend>Allergic to</legend>
      {ALLERGENS.map((name) => (
        <button
          key={name}
          type="button"
          className="chip"
          aria-pressed={chosen.includes(name)}
          onClick={() => toggle(name)}
        >
          {name.replace('_', ' ')}
        </button>
      ))}
    </fieldset>
  )
}
