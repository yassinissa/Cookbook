import { useMemo } from 'react'
import { Link } from 'react-router-dom'

import { Card } from '@/components/Card'
import { DishImage } from '@/components/DishImage'
import { Icon } from '@/components/Icon'
import { ChipRow } from '@/components/ListToolbar'
import { BiName, Page, PageHeader, SegmentedButtons } from '@/components/Page'
import { EmptyState, ErrorState, Skeleton } from '@/components/States'
import { useDishRecipes, useProductionRecipes, useReference } from '@/lib/queries'
import { categoryOptions, matchesText } from '@/lib/recipeFilters'
import { useProgressive } from '@/lib/useProgressive'
import { useSearchParamInput } from '@/lib/useSearchParamInput'
import { useStickyParams } from '@/lib/useStickyParams'
import { useAuth } from '@/auth/AuthProvider'
import { useI18n } from '@/i18n'
import type { DishRecipeListItem } from '@/types/api'

const DEFAULTS = { q: '', tab: '', branch: 'all', category: 'all', kitchen: 'all' }

interface GridProps {
  f: typeof DEFAULTS
  set: (patch: Partial<typeof DEFAULTS>) => void
}

/*
 * The staff-facing "what do I cook and how" screen — a photo-forward,
 * search-first guide with no costing, no pricing, no admin chrome. Full
 * CRUD stays on the regular Dish/Production screens (gated by
 * dish.edit/production.edit); this one is pure display, open to anyone
 * who can see recipes at all.
 */
export function KitchenPage() {
  const { t } = useI18n()
  const { can, loading } = useAuth()
  const showDishes = can('dish.view')
  const showProduction = can('production.view')
  const { values: f, set } = useStickyParams('kitchen', DEFAULTS)
  const [text, setText] = useSearchParamInput(f.q, (q) => set({ q }), 150)

  // Worked out on every render, not once on mount: the page opens before the
  // account has loaded, when no capability is granted yet.
  const activeTab = showDishes && (f.tab !== 'production' || !showProduction) ? 'dishes' : 'production'

  if (loading) {
    return (
      <Page>
        <CardGridSkeleton />
      </Page>
    )
  }
  if (!showDishes && !showProduction) {
    return (
      <Page stagger>
        <PageHeader eyebrow={t('kitchen.eyebrow')} title={t('kitchen.title')} />
        <EmptyState icon="lock" title={t('access.denied.title')} body={t('access.denied.body')} />
      </Page>
    )
  }

  return (
    <Page stagger>
      <PageHeader
        eyebrow={t('kitchen.eyebrow')}
        title={t('kitchen.title')}
        subtitle={t('kitchen.subtitle')}
      />

      {/* the search is the primary way in — big, unmissable, not a small
          filter input competing with tabs for attention */}
      <div className="card-lit relative mb-5 overflow-hidden rounded-card border border-hairline">
        <span aria-hidden className="spice-rail-h absolute inset-x-0 top-0 h-1" />
        <div className="flex items-center gap-3 px-4 py-3.5 sm:px-5">
          <Icon name="search" size={20} className="flex-none text-ink-subtle" />
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={t('kitchen.searchLarge')}
            aria-label={t('kitchen.searchLarge')}
            className="w-full border-0 bg-transparent font-display text-lg text-ink placeholder:text-ink-subtle focus:outline-none"
          />
        </div>
      </div>

      {showDishes && showProduction && (
        <div className="mb-5">
          <SegmentedButtons
            options={[
              { value: 'dishes', label: t('kitchen.tab.dishes') },
              { value: 'production', label: t('kitchen.tab.production') },
            ]}
            value={activeTab}
            onChange={(tab) => set({ tab })}
            label={t('kitchen.tab.label')}
          />
        </div>
      )}

      {activeTab === 'dishes' ? <DishGrid f={f} set={set} /> : <ProductionGrid f={f} set={set} />}
    </Page>
  )
}

function DishGrid({ f, set }: GridProps) {
  const { t, locale } = useI18n()
  const { data: recipes, isLoading, isError, refetch } = useDishRecipes()
  const { data: ref } = useReference()

  const branches = useMemo(() => {
    const counts = new Map<string, number>()
    for (const r of recipes ?? []) {
      if (r.branch_name) counts.set(r.branch_name, (counts.get(r.branch_name) ?? 0) + 1)
    }
    const known = new Map((ref?.branches ?? []).map((b) => [b.name_en, b]))
    return [...counts]
      .map(([value, count]) => ({
        value,
        count,
        label: (locale === 'ar' && known.get(value)?.name_ar) || value,
        order: known.get(value)?.sort_order ?? 9999,
      }))
      .sort((a, b) => a.order - b.order)
  }, [recipes, ref, locale])

  // Categories belong to a brand's menu: offered once a brand is picked, or
  // straight away for staff who only ever see one.
  const branch = branches.length === 1 ? branches[0].value : f.branch
  const branchDishes = useMemo(
    () => (branch === 'all' ? null : (recipes ?? []).filter((r) => r.branch_name === branch)),
    [recipes, branch],
  )
  const categories = useMemo(
    () => (branchDishes ? categoryOptions(branchDishes, ref?.categories, locale) : []),
    [branchDishes, ref, locale],
  )

  // Browsing reads like a menu board: one brand under its categories, or all
  // dishes under their brand. A search is one flat list.
  const searching = !!f.q.trim()
  const ordered = useMemo(() => {
    const list = (branchDishes ?? recipes ?? []).filter(
      (r) =>
        matchesText(r, f.q) && (!branchDishes || f.category === 'all' || r.category === f.category),
    )
    if (searching) return list
    const rank = new Map((branchDishes ? categories : branches).map((o, i) => [o.value, i]))
    const pos = (r: DishRecipeListItem) =>
      rank.get((branchDishes ? r.category : r.branch_name) ?? '') ?? rank.size
    return list.sort((a, b) => pos(a) - pos(b))
  }, [recipes, branchDishes, branches, categories, f.q, f.category, searching])

  const { visible, sentinel, hasMore } = useProgressive(ordered, `kitchen:${JSON.stringify(f)}`, 48)

  const groups = useMemo(() => {
    if (searching) return [{ label: null, items: visible }]
    const labels = new Map((branchDishes ? categories : branches).map((o) => [o.value, o.label]))
    const out: { label: string | null; items: DishRecipeListItem[] }[] = []
    for (const r of visible) {
      const label =
        labels.get((branchDishes ? r.category : r.branch_name) ?? '') ?? t('kitchen.uncategorized')
      if (out[out.length - 1]?.label !== label) out.push({ label, items: [] })
      out[out.length - 1].items.push(r)
    }
    return out
  }, [visible, searching, branchDishes, categories, branches, t])

  if (isLoading) return <CardGridSkeleton />
  if (isError) return <ErrorState title={t('state.errorGeneric')} onRetry={() => refetch()} />

  return (
    <>
      {branches.length > 1 && (
        <ChipRow
          className="mb-3"
          label={t('dishes.filter.branch')}
          value={branch}
          onChange={(b) => set({ branch: b, category: 'all' })}
          options={[{ value: 'all', label: t('kitchen.allCategories') }, ...branches]}
        />
      )}
      {categories.length > 1 && (
        <ChipRow
          className="mb-5"
          label={t('dishes.filter.category')}
          value={f.category}
          onChange={(category) => set({ category })}
          options={[{ value: 'all', label: t('kitchen.allCategories') }, ...categories]}
        />
      )}
      {ordered.length === 0 ? (
        <EmptyState
          icon="dish"
          title={recipes && recipes.length === 0 ? t('kitchen.dishes.emptyAll') : t('kitchen.empty')}
        />
      ) : (
        <div className="space-y-8">
          {groups.map((g) => (
            <div key={g.label ?? '_flat'}>
              {g.label && (
                <h2 className="mb-3 font-display text-base font-medium text-ink">{g.label}</h2>
              )}
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
                {g.items.map((r) => (
                  <Link
                    key={r.id}
                    to={`/kitchen/dishes/${r.id}`}
                    className="group overflow-hidden rounded-card border border-hairline bg-surface transition-colors hover:border-hairline-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)]"
                  >
                    <div className="aspect-[4/3] w-full bg-surface-sunken">
                      <DishImage src={r.image_url} name={r.name_en} rounded="rounded-none" />
                    </div>
                    <div className="p-3">
                      <BiName en={r.name_en} ar={r.name_ar} className="font-medium leading-snug text-ink" />
                      {r.branch_name && (
                        <p className="mt-0.5 truncate text-xs text-ink-subtle">{r.branch_name}</p>
                      )}
                    </div>
                  </Link>
                ))}
              </div>
            </div>
          ))}
          {hasMore && <div ref={sentinel} className="h-16" aria-hidden />}
        </div>
      )}
    </>
  )
}

function ProductionGrid({ f, set }: GridProps) {
  const { t } = useI18n()
  const { data: recipes, isLoading, isError, refetch } = useProductionRecipes()

  const kitchens = useMemo(
    () =>
      Array.from(new Set((recipes ?? []).map((r) => r.prep_kitchen_name).filter(Boolean))).sort() as string[],
    [recipes],
  )

  const visible = useMemo(
    () =>
      (recipes ?? []).filter(
        (r) => matchesText(r, f.q) && (f.kitchen === 'all' || r.prep_kitchen_name === f.kitchen),
      ),
    [recipes, f.q, f.kitchen],
  )

  if (isLoading) return <CardGridSkeleton />
  if (isError) return <ErrorState title={t('state.errorGeneric')} onRetry={() => refetch()} />

  return (
    <>
      {kitchens.length > 1 && (
        <ChipRow
          className="mb-5"
          label={t('production.filter.kitchen')}
          value={f.kitchen}
          onChange={(kitchen) => set({ kitchen })}
          options={[
            { value: 'all', label: t('kitchen.allCategories') },
            ...kitchens.map((k) => ({ value: k, label: k })),
          ]}
        />
      )}
      {visible.length === 0 ? (
        <EmptyState
          icon="production"
          title={recipes && recipes.length === 0 ? t('kitchen.production.emptyAll') : t('kitchen.empty')}
        />
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {visible.map((r) => (
            <Link
              key={r.id}
              to={`/kitchen/production/${r.id}`}
              className="flex items-center gap-3 rounded-card border border-hairline bg-surface p-4 transition-colors hover:border-hairline-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)]"
            >
              <span className="flex h-11 w-11 flex-none items-center justify-center rounded-full bg-surface-sunken text-ink-subtle">
                <Icon name="production" size={20} />
              </span>
              <div className="min-w-0">
                <BiName en={r.name_en} ar={r.name_ar} className="font-medium text-ink" />
                <p className="mt-0.5 truncate text-xs text-ink-subtle">
                  {[r.prep_kitchen_name, r.output_qty && `${r.output_qty} ${r.output_unit_code ?? ''}`]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              </div>
            </Link>
          ))}
        </div>
      )}
    </>
  )
}

function CardGridSkeleton() {
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
      {Array.from({ length: 8 }).map((_, i) => (
        <Card key={i} className="overflow-hidden">
          <Skeleton className="aspect-[4/3] w-full rounded-none" />
          <div className="p-3">
            <Skeleton className="h-4 w-3/4" />
          </div>
        </Card>
      ))}
    </div>
  )
}
