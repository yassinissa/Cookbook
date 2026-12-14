import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { Button } from '@/components/Button'
import { Card } from '@/components/Card'
import { DishImage } from '@/components/DishImage'
import { FoodCostValue } from '@/components/Meter'
import { Icon } from '@/components/Icon'
import { ChipRow, FilterSelect, ListToolbar } from '@/components/ListToolbar'
import { Page, PageHeader, BiName } from '@/components/Page'
import { RatingPill } from '@/components/Pill'
import { EmptyState, ErrorState, Skeleton } from '@/components/States'
import { useToast } from '@/components/Toast'
import { downloadOverTarget } from '@/lib/api'
import { parseApiError } from '@/lib/parseApiError'
import { useDishRecipes, useReference } from '@/lib/queries'
import { useAuth } from '@/auth/AuthProvider'
import { cn } from '@/lib/cn'
import { foodCostPct, kwd } from '@/lib/format'
import { categoryOptions, matchesShow, matchesText } from '@/lib/recipeFilters'
import { useProgressive } from '@/lib/useProgressive'
import { useStickyParams } from '@/lib/useStickyParams'
import { useI18n } from '@/i18n'
import { BranchFoodCostStrip } from './BranchFoodCostStrip'
import type { MessageKey } from '@/i18n/messages'
import type { DishRecipeListItem } from '@/types/api'

const DEFAULTS = { q: '', branch: 'all', category: 'all', show: 'all', sort: 'name' }

const pctOf = (r: DishRecipeListItem) => foodCostPct(r.cost, r.selling_price)

const SORT_VALUE: Record<string, (r: DishRecipeListItem) => number | null> = {
  cost: pctOf,
  price: (r) => (r.selling_price === null ? null : Number(r.selling_price)),
}

export function DishListPage() {
  const { t, locale } = useI18n()
  const { can } = useAuth()
  const navigate = useNavigate()
  const { data: recipes, isLoading, isError, refetch } = useDishRecipes()
  const { data: ref } = useReference()
  const canEdit = can('dish.edit')
  const canSeeCost = can('costing.view')

  const { values: f, set, reset, activeCount } = useStickyParams('dishes', DEFAULTS)
  const toast = useToast()
  const [exporting, setExporting] = useState(false)
  const exportOver = async () => {
    setExporting(true)
    try {
      await downloadOverTarget(f.branch === 'all' ? undefined : f.branch)
      toast.success(t('dishes.over.done'))
    } catch (e) {
      toast.error(parseApiError(e).message)
    } finally {
      setExporting(false)
    }
  }
  const setBranch = (branch: string) => set({ branch, category: 'all' })

  // Every branch we operate, in menu order — not just the ones that happen to
  // have a recipe.
  const branches = useMemo(
    () => (ref?.branches ?? []).slice().sort((a, b) => a.sort_order - b.sort_order),
    [ref],
  )

  // Each brand has its own menu, so categories only mean something once one is
  // picked — or when every dish this person can see belongs to the same one.
  const branchDishes = useMemo(() => {
    const all = recipes ?? []
    if (f.branch !== 'all') return all.filter((r) => r.branch_name === f.branch)
    return all.every((r) => r.branch_name === all[0].branch_name) ? all : null
  }, [recipes, f.branch])
  const categories = useMemo(
    () => (branchDishes ? categoryOptions(branchDishes, ref?.categories, locale) : []),
    [branchDishes, ref, locale],
  )

  const matching = useMemo(() => {
    const list = (branchDishes ?? recipes ?? []).filter(
      (r) =>
        matchesText(r, f.q) &&
        matchesShow(r, f.show) &&
        (!branchDishes || f.category === 'all' || r.category === f.category),
    )
    const [col, dir] = f.sort.split('-')
    const value = SORT_VALUE[col]
    if (!value) return dir === 'desc' ? list.reverse() : list // the API sorts by name
    return list.sort((a, b) => {
      const [x, y] = [value(a), value(b)]
      if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1 // blanks last
      return dir === 'desc' ? y - x : x - y
    })
  }, [recipes, branchDishes, f.q, f.show, f.category, f.sort])

  const { visible, sentinel, hasMore } = useProgressive(matching, `dishes:${JSON.stringify(f)}`)
  const activeFilters = activeCount(['q', 'sort'])
  const narrowed = activeFilters > 0 || !!f.q

  const showOptions = [
    'all',
    ...(canSeeCost ? ['attention', 'over', 'uncosted', 'noprice'] : []),
    'flagged',
    'ok',
  ].map((value) => ({ value, label: t(`dishes.show.${value}` as MessageKey) }))

  const total = recipes ? t('dishes.count', { n: recipes.length }) : undefined

  return (
    <Page stagger>
      <PageHeader
        eyebrow={t('app.group')}
        title={t('dishes.title')}
        subtitle={total && narrowed ? t('list.showing', { n: matching.length, total }) : total}
        actions={
          <>
            {canSeeCost && f.show === 'over' && (
              <Button variant="secondary" icon="documents" loading={exporting} onClick={exportOver}>
                {t('dishes.over.export')}
              </Button>
            )}
            {canEdit && (
              <Button variant="primary" icon="plus" onClick={() => navigate('/recipes/dishes/new')}>
                {t('action.newRecipe')}
              </Button>
            )}
          </>
        }
      />

      {isError && <ErrorState body={t('state.retryHint')} onRetry={() => refetch()} />}

      {canSeeCost && !isError && <BranchFoodCostStrip selected={f.branch} onSelect={setBranch} />}

      {(recipes || isLoading) && (
        <ListToolbar
          search={f.q}
          onSearch={(q) => set({ q })}
          placeholder={t('dishes.search')}
          activeCount={activeFilters}
          onClear={() => set({ branch: 'all', category: 'all', show: 'all' })}
        >
          <FilterSelect
            label={t('dishes.filter.branch')}
            value={f.branch}
            onChange={setBranch}
            options={[
              { value: 'all', label: t('dishes.filter.all') },
              ...branches.map((b) => ({
                value: b.name_en,
                label: locale === 'ar' && b.name_ar ? b.name_ar : b.name_en,
              })),
            ]}
          />
          <FilterSelect
            label={t('dishes.filter.show')}
            value={f.show}
            onChange={(show) => set({ show })}
            options={showOptions}
          />
        </ListToolbar>
      )}

      {categories.length > 1 && (
        <ChipRow
          className="mb-4"
          label={t('dishes.filter.category')}
          value={f.category}
          onChange={(category) => set({ category })}
          options={[
            { value: 'all', label: t('dishes.filter.all'), count: branchDishes?.length },
            ...categories,
          ]}
        />
      )}

      {isLoading && <ListSkeleton />}

      {recipes && matching.length === 0 && (
        <EmptyState
          icon="dish"
          title={recipes.length === 0 ? t('dishes.emptyAll') : t('dishes.empty')}
          body={narrowed ? t('list.noMatch.hint') : undefined}
          action={
            narrowed
              ? { label: t('action.clearFilters'), onClick: reset }
              : canEdit
              ? { label: t('action.newRecipe'), icon: 'plus', onClick: () => navigate('/recipes/dishes/new') }
              : undefined
          }
        />
      )}

      {recipes && visible.length > 0 && (
        <>
          {/* desktop table */}
          <Card elevated rail="idle" className="hidden overflow-hidden md:block">
            <div className="scroll-x">
              <table className="w-full min-w-[840px] text-sm">
                <thead>
                  <tr className="border-b border-hairline bg-surface-sunken text-[11px] uppercase tracking-[0.06em] text-ink-subtle">
                    <SortHeader col="name" sort={f.sort} onSort={(sort) => set({ sort })} className="px-4">
                      {t('dishes.col.name')}
                    </SortHeader>
                    <th className="px-3 py-2.5 text-start font-semibold">{t('dishes.col.code')}</th>
                    <th className="px-3 py-2.5 text-start font-semibold">{t('dishes.col.branch')}</th>
                    <th className="px-3 py-2.5 text-start font-semibold">{t('dishes.col.station')}</th>
                    <SortHeader col="cost" sort={f.sort} onSort={(sort) => set({ sort })} end>
                      {t('dishes.col.foodCost')}
                    </SortHeader>
                    <SortHeader col="price" sort={f.sort} onSort={(sort) => set({ sort })} end>
                      {t('dishes.col.price')}
                    </SortHeader>
                    <th className="px-4 py-2.5 text-end font-semibold">{t('dishes.col.rating')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline">
                  {visible.map((r) => (
                    <tr
                      key={r.id}
                      onClick={() => navigate(`/recipes/dishes/${r.id}`)}
                      className="cursor-pointer transition-colors hover:bg-surface-sunken"
                    >
                      <td className="px-4 py-2">
                        <div className="flex items-center gap-3">
                          <span className="h-9 w-9 flex-none overflow-hidden rounded-md ring-1 ring-hairline">
                            <DishImage src={r.image_url} name={r.name_en} rounded="rounded-md" />
                          </span>
                          <span>
                            <Link
                              to={`/recipes/dishes/${r.id}`}
                              onClick={(e) => e.stopPropagation()}
                              className="hover:underline"
                            >
                              <BiName en={r.name_en} ar={r.name_ar} className="font-medium" />
                            </Link>
                            {r.version > 1 && (
                              <span className="ms-2 text-2xs text-ink-subtle">v{r.version}</span>
                            )}
                          </span>
                        </div>
                      </td>
                      <td className="tnum px-3 py-2.5 font-mono text-xs text-ink-subtle">
                        {r.recipe_code || '—'}
                      </td>
                      <td className="px-3 py-2.5 text-ink-muted">{r.branch_name || '—'}</td>
                      <td className="px-3 py-2.5 text-ink-muted">{r.section_name || '—'}</td>
                      <td className="px-3 py-2.5 text-end">
                        <FoodCostValue value={pctOf(r)} />
                      </td>
                      <td className="tnum px-3 py-2.5 text-end font-mono text-ink">
                        {kwd(r.selling_price)}
                      </td>
                      <td className="px-4 py-2.5 text-end">
                        <div className="flex justify-end">
                          <RatingPill status={r.rating_status} rating={r.rating} />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {/* mobile cards */}
          <ul className="space-y-2 md:hidden">
            {visible.map((r) => (
              <li key={r.id}>
                <Link
                  to={`/recipes/dishes/${r.id}`}
                  className="flex gap-3 rounded-card border border-hairline bg-surface p-3 transition-colors active:bg-surface-sunken"
                >
                  <span className="h-16 w-16 flex-none overflow-hidden rounded-lg ring-1 ring-hairline">
                    <DishImage src={r.image_url} name={r.name_en} rounded="rounded-lg" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2">
                      <BiName en={r.name_en} ar={r.name_ar} className="font-medium" />
                      <RatingPill status={r.rating_status} rating={r.rating} />
                    </div>
                    <div className="mt-1.5 flex items-center justify-between text-[13px]">
                      <span className="truncate text-ink-subtle">
                        {[r.branch_name, r.recipe_code && `#${r.recipe_code}`].filter(Boolean).join(' · ')}
                      </span>
                      <span className="flex flex-none items-center gap-3">
                        <FoodCostValue value={pctOf(r)} />
                        <span className="tnum text-ink">{kwd(r.selling_price)}</span>
                      </span>
                    </div>
                  </div>
                </Link>
              </li>
            ))}
          </ul>
          {hasMore && <div ref={sentinel} className="h-16" aria-hidden />}
        </>
      )}
    </Page>
  )
}

/** Click to sort, again to reverse. Cost and price start from the highest —
 *  that's the end people come looking for. */
function SortHeader({
  col,
  sort,
  onSort,
  end,
  className = 'px-3',
  children,
}: {
  col: string
  sort: string
  onSort: (sort: string) => void
  end?: boolean
  className?: string
  children: string
}) {
  const [current, dir] = sort.split('-')
  const active = current === col
  const desc = dir === 'desc'
  const next = active ? (desc ? col : `${col}-desc`) : end ? `${col}-desc` : col
  return (
    <th
      aria-sort={active ? (desc ? 'descending' : 'ascending') : 'none'}
      className={cn('py-1 font-semibold', end ? 'text-end' : 'text-start', className)}
    >
      <button
        type="button"
        onClick={() => onSort(next)}
        className={cn(
          'inline-flex items-center gap-1 whitespace-nowrap py-1.5 uppercase tracking-[0.06em] hover:text-ink',
          active && 'text-ink',
        )}
      >
        {children}
        <Icon
          name="chevronDown"
          size={11}
          className={cn('flex-none', !active && 'opacity-40', active && !desc && 'rotate-180')}
        />
      </button>
    </th>
  )
}

function ListSkeleton() {
  return (
    <Card className="overflow-hidden">
      {Array.from({ length: 8 }).map((_, i) => (
        <div key={i} className="flex items-center gap-3 border-b border-hairline px-4 py-2.5 last:border-0">
          <Skeleton className="h-9 w-9 flex-none rounded-md" />
          <Skeleton className="h-4 w-48" />
          <Skeleton className="h-4 w-16" />
          <Skeleton className="ms-auto h-4 w-12" />
          <Skeleton className="h-4 w-14" />
        </div>
      ))}
    </Card>
  )
}
