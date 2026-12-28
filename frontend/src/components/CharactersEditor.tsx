import { Plus, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input, Label } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { HOUSE_NAMES, type Character } from '@/lib/api'

export const MAX_SKILL = 300

/** Problems that would make the server reject the list (spec 09 Settings). */
export function characterErrors(chars: Character[]): string[] {
  const out: string[] = []
  const seen = new Set<string>()
  chars.forEach((c, i) => {
    const name = c.name.trim()
    const who = name || `Character ${i + 1}`
    if (!name) out.push(`${who}: a name is needed`)
    else if (name.length > 40) out.push(`${who}: the name is longer than 40 characters`)
    else if (seen.has(name.toLowerCase())) out.push(`${who}: the name is used twice`)
    seen.add(name.toLowerCase())
    const profs = new Set<number>()
    for (const p of c.professions) {
      if (profs.has(p.id)) out.push(`${who}: a profession is listed twice`)
      profs.add(p.id)
      if (p.skill != null && (!Number.isInteger(p.skill) || p.skill < 1 || p.skill > MAX_SKILL)) out.push(`${who}: skill must be 1 to ${MAX_SKILL} or empty`)
    }
  })
  return out
}

/** Characters with their professions (P09). Crafting on a house uses the union of the professions
 * of those entered for it or for Blackwater (spec 08 section 2), so a new one starts at home. */
export function CharactersEditor({
  value,
  onChange,
  home,
  houses,
  professions,
}: {
  value: Character[]
  onChange: (v: Character[]) => void
  home: number
  houses: number[]
  professions: { id: number; name: string }[]
}) {
  const set = (i: number, c: Character) => onChange(value.map((x, j) => (j === i ? c : x)))
  return (
    <div className="flex flex-col gap-3" data-testid="characters">
      {value.length === 0 && <p className="text-sm text-muted">No character yet.</p>}
      {value.map((c, i) => (
        <fieldset key={i} className="flex flex-col gap-3 rounded-md border p-3">
          <legend className="sr-only">Character {i + 1}</legend>
          <div className="flex flex-wrap items-end gap-3">
            <div className="flex flex-col gap-1">
              <Label htmlFor={`char-${i}-name`}>Name</Label>
              <Input id={`char-${i}-name`} value={c.name} maxLength={40} onChange={(e) => set(i, { ...c, name: e.target.value })} className="h-9 w-44" />
            </div>
            <div className="flex flex-col gap-1">
              <Label htmlFor={`char-${i}-house`}>House</Label>
              <Select id={`char-${i}-house`} className="w-36" value={c.house_id} onChange={(e) => set(i, { ...c, house_id: Number(e.target.value) })}>
                {houses.map((h) => (
                  <option key={h} value={h}>
                    {HOUSE_NAMES[h] ?? h}
                  </option>
                ))}
              </Select>
            </div>
            <Button type="button" variant="ghost" size="sm" className="ml-auto" onClick={() => onChange(value.filter((_, j) => j !== i))} aria-label={`Remove ${c.name || 'character'}`}>
              <Trash2 /> Remove
            </Button>
          </div>
          <div className="flex flex-col gap-2">
            {c.professions.map((p, k) => (
              <div key={k} className="flex flex-wrap items-center gap-2">
                <Select
                  aria-label="Profession"
                  className="w-48"
                  value={p.id}
                  onChange={(e) => set(i, { ...c, professions: c.professions.map((x, m) => (m === k ? { ...x, id: Number(e.target.value) } : x)) })}
                >
                  {professions.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
                </Select>
                <Input
                  aria-label="Skill"
                  type="number"
                  min={1}
                  max={MAX_SKILL}
                  placeholder="skill"
                  value={p.skill ?? ''}
                  onChange={(e) =>
                    set(i, {
                      ...c,
                      professions: c.professions.map((x, m) => (m === k ? { ...x, skill: e.target.value === '' ? null : Number(e.target.value) } : x)),
                    })
                  }
                  className="h-9 w-24"
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label="Remove profession"
                  onClick={() => set(i, { ...c, professions: c.professions.filter((_, m) => m !== k) })}
                >
                  <Trash2 />
                </Button>
              </div>
            ))}
            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={professions.length === 0}
                onClick={() => {
                  const free = professions.find((o) => !c.professions.some((x) => x.id === o.id)) ?? professions[0]
                  set(i, { ...c, professions: [...c.professions, { id: free.id, skill: null }] })
                }}
              >
                <Plus /> Profession
              </Button>
            </div>
          </div>
        </fieldset>
      ))}
      <div>
        <Button type="button" variant="outline" size="sm" onClick={() => onChange([...value, { name: '', house_id: home, professions: [] }])}>
          <Plus /> Character
        </Button>
      </div>
    </div>
  )
}
