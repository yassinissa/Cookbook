import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { Button } from '@/components/Button'
import { Card } from '@/components/Card'
import { SearchInput } from '@/components/ListToolbar'
import { Page, PageHeader } from '@/components/Page'
import { EmptyState, ErrorState, Skeleton } from '@/components/States'
import { Pill } from '@/components/Pill'
import { useModifierGroups, useDishModifiers } from '@/lib/queries'
import { cn } from '@/lib/cn'
import { matchesText } from '@/lib/recipeFilters'
import { useProgressive } from '@/lib/useProgressive'
import { useI18n } from '@/i18n'
import type { ModifierGroup } from '@/types/api'
import { ModifierGroupEditor } from './ModifierGroupEditor'
import { DishModifierDrawer } from './DishModifierDrawer'
import { ReadinessTab } from './ReadinessTab'
import { DeductionTab } from './DeductionTab'

const TABS = ['groups', 'dishes', 'readiness', 'deduction'] as const
type Tab = (typeof TABS)[number]

/** `?tab=` / `?group=` / `?dish=` deep-link here — the Sales deduction tab's
 *  "Open …" buttons land straight on the group editor or a dish's modifiers. */
function useParam(name: string) {
  const [params, setParams] = useSearchParams()
  const set = (value: string | null) =>
    setParams((p) => {
      const next = new URLSearchParams(p)
      if (value) next.set(name, value)
      else next.delete(name)
      return next
    }, { replace: true })
  return [params.get(name), set] as const
}

export function ModifiersPage() {
  const { t } = useI18n()
  const [tabParam, setTabParam] = useParam('tab')
  const tab: Tab = (TABS as readonly string[]).includes(tabParam ?? '') ? (tabParam as Tab) : 'groups'
  const setTab = (key: Tab) => setTabParam(key === 'groups' ? null : key)
  const { data: groups } = useModifierGroups()
  const needsData = (groups ?? []).reduce((n, g) => n + (g.needs_data_count ?? 0), 0)

  return (
    <Page stagger>
      <PageHeader title={t('mods.title')} subtitle={t('mods.subtitle')} />

      <div role="tablist" className="scroll-x mb-6 flex gap-1 border-b border-hairline">
        {TABS.map((key) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={cn(
              'flex flex-none items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors',
              'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)]',
              tab === key ? 'border-accent text-ink' : 'border-transparent text-ink-subtle hover:text-ink',
            )}
          >
            {t(`mods.tab.${key}`)}
            {key === 'readiness' && needsData > 0 && (
              <Pill tone="warning">{needsData}</Pill>
            )}
          </button>
        ))}
      </div>

      {tab === 'groups' && <GroupsTab />}
      {tab === 'dishes' && <DishesTab />}
      {tab === 'readiness' && <ReadinessTab />}
      {tab === 'deduction' && <DeductionTab />}
    </Page>
  )
}

function GroupsTab() {
  const { t } = useI18n()
  const { data, isLoading, isError, refetch } = useModifierGroups()
  const [picked, setEditing] = useState<ModifierGroup | null>(null)
  const [creating, setCreating] = useState(false)
  const [linked, setLinked] = useParam('group')
  const [q, setQ] = useState('')
  const matching = (data ?? []).filter((g) => matchesText(g, q))

  if (isLoading) return <Skeleton className="h-72" />
  if (isError) return <ErrorState title={t('mods.title')} onRetry={() => refetch()} />

  const groups = data ?? []
  const editing = picked ?? (linked ? groups.find((g) => g.id === linked) ?? null : null)

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <SearchInput
          value={q}
          onChange={setQ}
          placeholder={t('mods.search')}
          className="min-w-0 flex-1 sm:max-w-xs"
        />
        <Button variant="primary" icon="plus" onClick={() => setCreating(true)}>
          {t('mods.new')}
        </Button>
      </div>

      {groups.length === 0 ? (
        <EmptyState
          icon="pos"
          title={t('mods.empty')}
          body={t('mods.empty.hint')}
          action={{ label: t('mods.new'), icon: 'plus', onClick: () => setCreating(true) }}
        />
      ) : matching.length === 0 ? (
        <EmptyState icon="search" title={t('mods.noMatch')} />
      ) : (
        <Card elevated className="overflow-hidden">
          <div className="scroll-x">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-2xs uppercase tracking-wide text-ink-subtle">
                  <th className="px-4 py-2 text-start font-medium">{t('mods.col.group')}</th>
                  <th className="px-3 py-2 text-end font-medium">{t('mods.col.options')}</th>
                  <th className="px-3 py-2 text-end font-medium">{t('mods.col.dishes')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline">
                {matching.map((g) => (
                  <tr
                    key={g.id}
                    onClick={() => setEditing(g)}
                    className="cursor-pointer hover:bg-surface-sunken"
                  >
                    <td className="px-4 py-2.5">
                      <span className="font-medium text-ink">{g.name_en}</span>
                      {g.name_ar && <span dir="rtl" className="ms-2 text-xs text-ink-subtle">{g.name_ar}</span>}
                    </td>
                    <td className="tnum px-3 py-2.5 text-end text-ink-muted">{g.option_count}</td>
                    <td className="tnum px-3 py-2.5 text-end text-ink-muted">{g.dish_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {(creating || editing) && (
        <ModifierGroupEditor
          group={editing}
          open
          onClose={() => {
            setCreating(false)
            setEditing(null)
            if (linked) setLinked(null)
          }}
        />
      )}
    </div>
  )
}

function DishesTab() {
  const { t } = useI18n()
  const { data, isLoading, isError, refetch } = useDishModifiers()
  const [dishId, setDishId] = useParam('dish')
  const [q, setQ] = useState('')
  const matching = (data ?? []).filter((d) => matchesText(d, q))
  const { visible, sentinel, hasMore } = useProgressive(matching, `mods-dishes:${q}`)

  if (isLoading) return <Skeleton className="h-72" />
  if (isError) return <ErrorState title={t('mods.title')} onRetry={() => refetch()} />

  return (
    <div>
      <SearchInput
        value={q}
        onChange={setQ}
        placeholder={t('dishes.search')}
        className="mb-4 sm:max-w-xs"
      />
      {matching.length === 0 && <EmptyState icon="search" title={t('mods.noMatch')} />}
      <Card elevated className={matching.length ? 'overflow-hidden' : 'hidden'}>
        <div className="scroll-x">
          <table className="w-full min-w-[560px] text-sm">
            <thead>
              <tr className="text-2xs uppercase tracking-wide text-ink-subtle">
                <th className="px-4 py-2 text-start font-medium">{t('dishes.col.name')}</th>
                <th className="px-3 py-2 text-start font-medium">{t('dishes.col.category')}</th>
                <th className="px-3 py-2 text-end font-medium">{t('mods.col.group')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-hairline">
              {visible.map((d) => (
                <tr
                  key={d.id}
                  onClick={() => setDishId(d.id)}
                  className="cursor-pointer hover:bg-surface-sunken"
                >
                  <td className="px-4 py-2.5">
                    <span className="font-medium text-ink">{d.name_en}</span>
                    {d.name_ar && <span dir="rtl" className="ms-2 text-xs text-ink-subtle">{d.name_ar}</span>}
                  </td>
                  <td className="px-3 py-2.5 text-ink-muted">{d.category_name ?? '—'}</td>
                  <td className="px-3 py-2.5 text-end">
                    {d.group_count === 0 ? (
                      <span className="text-ink-subtle">—</span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5">
                        {d.needs_data_count > 0 && (
                          <Pill tone="warning" icon="warning">{d.needs_data_count}</Pill>
                        )}
                        <Pill tone="neutral">
                          {t('mods.dish.count', { groups: d.group_count, forced: d.forced_count })}
                        </Pill>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {hasMore && <div ref={sentinel} className="h-16" aria-hidden />}
      {dishId && <DishModifierDrawer dishId={dishId} onClose={() => setDishId(null)} />}
    </div>
  )
}
