import { foodCostPct } from './format'
import type { DishRecipeListItem, MenuCategory } from '@/types/api'

/** What the dish list can narrow to — the same reasons the dashboard's
 *  "Needs attention" card gives, so its links open the same dishes. */
export type DishShow = 'all' | 'attention' | 'over' | 'uncosted' | 'noprice' | 'flagged' | 'ok'

export const TARGET_PCT = 30

export function matchesShow(r: DishRecipeListItem, show: string): boolean {
  const over = (foodCostPct(r.cost, r.selling_price) ?? 0) > TARGET_PCT
  const uncosted = !(Number(r.cost) > 0) || !!r.has_uncosted_lines
  const noprice = r.selling_price === null
  const flagged = r.rating_status === 'fix' || r.rating_status === 'attention'
  switch (show) {
    case 'attention':
      return over || uncosted || noprice || flagged
    case 'over':
      return over
    case 'uncosted':
      return uncosted
    case 'noprice':
      return noprice
    case 'flagged':
      return flagged
    case 'ok':
      return r.rating_status === 'ok'
    default:
      return true
  }
}

/** Categories used by these dishes, in menu order, with how many each holds. */
export function categoryOptions(
  dishes: DishRecipeListItem[],
  reference: MenuCategory[] | undefined,
  locale: string,
) {
  const counts = new Map<string, { name: string; count: number }>()
  for (const d of dishes) {
    if (!d.category || !d.category_name) continue
    const row = counts.get(d.category)
    if (row) row.count += 1
    else counts.set(d.category, { name: d.category_name, count: 1 })
  }
  const ref = new Map((reference ?? []).map((c) => [c.id, c]))
  return [...counts]
    .map(([id, { name, count }]) => ({
      value: id,
      label: (locale === 'ar' && ref.get(id)?.name_ar) || name,
      order: ref.get(id)?.sort_order ?? 9999,
      count,
    }))
    .sort((a, b) => a.order - b.order || a.label.localeCompare(b.label))
}

export function matchesText(r: { name_en: string; name_ar: string; recipe_code?: string }, q: string) {
  const query = q.trim().toLowerCase()
  return (
    !query ||
    r.name_en.toLowerCase().includes(query) ||
    r.name_ar.includes(query) ||
    (r.recipe_code ?? '').toLowerCase().includes(query)
  )
}
