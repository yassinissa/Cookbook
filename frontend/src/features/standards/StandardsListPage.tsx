import { useMemo } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { Card } from '@/components/Card'
import { Icon } from '@/components/Icon'
import { FilterButtons, FilterSelect, ListToolbar } from '@/components/ListToolbar'
import { Page, PageHeader, BiName } from '@/components/Page'
import { Pill } from '@/components/Pill'
import { Stat } from '@/components/Stat'
import { EmptyState, ErrorState, Skeleton } from '@/components/States'
import { useDishStandards } from '@/lib/queries'
import { shortDate } from '@/lib/format'
import { matchesText } from '@/lib/recipeFilters'
import { useProgressive } from '@/lib/useProgressive'
import { useStickyParams } from '@/lib/useStickyParams'
import { useI18n } from '@/i18n'
import type { DishStandardListItem } from '@/types/api'

const DEFAULTS = { q: '', branch: 'all', status: 'all' }

function statusOf(r: DishStandardListItem): 'approved' | 'review' | 'missing' {
  if (!r.has_standard) return 'missing'
  if (r.needs_review) return 'review'
  return 'approved'
}

function StatusPill({ r }: { r: DishStandardListItem }) {
  const { t } = useI18n()
  const s = statusOf(r)
  if (s === 'missing') return <Pill tone="neutral">{t('standards.status.missing')}</Pill>
  if (s === 'review')
    return (
      <Pill tone="warning" icon="warning">
        {t('standards.status.review')}
      </Pill>
    )
  return (
    <Pill tone="success" icon="check">
      {t('standards.status.approved')}
    </Pill>
  )
}

export function StandardsListPage() {
  const { t, locale } = useI18n()
  const navigate = useNavigate()
  const { data: rows, isLoading, isError, refetch } = useDishStandards()

  const { values: f, set, reset, activeCount } = useStickyParams('standards', DEFAULTS)

  const branches = useMemo(
    () => Array.from(new Set((rows ?? []).map((r) => r.branch_name).filter(Boolean))).sort(),
    [rows],
  )

  // the figures follow the branch picked, so a brand can read its own coverage
  const scoped = useMemo(
    () => (rows ?? []).filter((r) => f.branch === 'all' || r.branch_name === f.branch),
    [rows, f.branch],
  )
  const summary = useMemo(() => {
    const withStd = scoped.filter((r) => r.has_standard).length
    const review = scoped.filter((r) => r.has_standard && r.needs_review).length
    return { total: scoped.length, withStd, review, missing: scoped.length - withStd }
  }, [scoped])
  const missingDishes = useMemo(() => scoped.filter((r) => !r.has_standard), [scoped])

  const matching = useMemo(
    () => scoped.filter((r) => matchesText(r, f.q) && (f.status === 'all' || statusOf(r) === f.status)),
    [scoped, f.q, f.status],
  )
  const { visible, sentinel, hasMore } = useProgressive(matching, `standards:${JSON.stringify(f)}`)

  const coveragePct = summary.total ? Math.round((summary.withStd / summary.total) * 100) : 0

  return (
    <Page stagger>
      <PageHeader
        eyebrow={t('app.group')}
        title={t('standards.title')}
        subtitle={rows ? t('standards.count', { n: rows.length }) : t('standards.subtitle')}
      />

      {isError && <ErrorState body={t('state.retryHint')} onRetry={() => refetch()} />}
      {isLoading && <ListSkeleton />}

      {rows && (
        <>
          <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Stat
              className="col-span-2 sm:col-span-1"
              label={t('standards.kpi.coverage')}
              value={summary.withStd}
              suffix={`/${summary.total}`}
              note={t('standards.kpi.coverageNote', { total: summary.total })}
              tone={coveragePct >= 80 ? 'good' : coveragePct >= 50 ? 'neutral' : 'warn'}
            />
            <Stat
              label={t('standards.kpi.review')}
              value={summary.review}
              note={t('standards.kpi.reviewNote')}
              tone={summary.review > 0 ? 'warn' : 'good'}
            />
            <Stat
              label={t('standards.kpi.missing')}
              value={summary.missing}
              note={t('standards.kpi.missingNote')}
              tone={summary.missing > 0 ? 'warn' : 'good'}
            />
          </div>

          {missingDishes.length > 0 && (
            <Card elevated rail="alert" className="mb-5">
              <div className="p-4">
                <p className="flex items-center gap-1.5 text-sm font-semibold text-ink">
                  <Icon name="warning" size={14} className="text-warning-ink" />
                  {t('standards.gap.title')}
                </p>
                <p className="mt-0.5 text-xs text-ink-subtle">
                  {t('standards.gap.body', { n: missingDishes.length })}
                </p>
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {missingDishes.slice(0, 12).map((d) => (
                    <Link
                      key={d.id}
                      to={`/standards/${d.id}`}
                      className="rounded-full border border-hairline-strong px-3 py-2 text-xs font-medium text-ink-muted transition-colors hover:bg-surface-sunken lg:px-2.5 lg:py-1"
                    >
                      {d.name_en}
                    </Link>
                  ))}
                  {missingDishes.length > 12 && (
                    <span className="px-1 py-1 text-xs text-ink-subtle">
                      +{missingDishes.length - 12}
                    </span>
                  )}
                </div>
              </div>
            </Card>
          )}

          <ListToolbar
            search={f.q}
            onSearch={(q) => set({ q })}
            placeholder={t('dishes.search')}
            activeCount={activeCount(['q'])}
            onClear={() => set({ branch: 'all', status: 'all' })}
          >
            {branches.length > 1 && (
              <FilterSelect
                label={t('standards.filter.branch')}
                value={f.branch}
                onChange={(branch) => set({ branch })}
                options={[
                  { value: 'all', label: t('standards.filter.all') },
                  ...branches.map((b) => ({ value: b, label: b })),
                ]}
              />
            )}
            <FilterButtons
              label={t('standards.filter.status')}
              value={f.status}
              onChange={(status) => set({ status })}
              options={[
                { value: 'all', label: t('standards.filter.all') },
                { value: 'approved', label: t('standards.filter.approved') },
                { value: 'review', label: t('standards.filter.review') },
                { value: 'missing', label: t('standards.filter.missing') },
              ]}
            />
          </ListToolbar>

          {matching.length === 0 ? (
            <EmptyState
              icon="standards"
              title={rows.length === 0 ? t('standards.emptyAll') : t('standards.empty')}
              body={rows.length ? t('list.noMatch.hint') : undefined}
              action={rows.length ? { label: t('action.clearFilters'), onClick: reset } : undefined}
            />
          ) : (
            <>
              {/* desktop table */}
              <Card elevated rail="idle" className="hidden overflow-hidden md:block">
                <div className="scroll-x">
                  <table className="w-full min-w-[860px] text-sm">
                    <thead>
                      <tr className="border-b border-hairline bg-surface-sunken text-[11px] uppercase tracking-[0.06em] text-ink-subtle">
                        <th className="px-4 py-2.5 text-start font-semibold">
                          {t('standards.col.dish')}
                        </th>
                        <th className="px-3 py-2.5 text-start font-semibold">
                          {t('standards.col.branch')}
                        </th>
                        <th className="px-3 py-2.5 text-start font-semibold">
                          {t('standards.col.coverage')}
                        </th>
                        <th className="px-3 py-2.5 text-end font-semibold">
                          {t('standards.col.portion')}
                        </th>
                        <th className="px-3 py-2.5 text-end font-semibold">
                          {t('standards.col.temp')}
                        </th>
                        <th className="px-3 py-2.5 text-end font-semibold">
                          {t('standards.col.taste')}
                        </th>
                        <th className="px-4 py-2.5 text-end font-semibold">
                          {t('standards.col.status')}
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-hairline">
                      {visible.map((r) => (
                        <tr
                          key={r.id}
                          onClick={() => navigate(`/standards/${r.id}`)}
                          className="cursor-pointer transition-colors hover:bg-surface-sunken"
                        >
                          <td className="px-4 py-2.5">
                            <Link
                              to={`/standards/${r.id}`}
                              onClick={(e) => e.stopPropagation()}
                              className="hover:underline"
                            >
                              <BiName en={r.name_en} ar={r.name_ar} className="font-medium" />
                            </Link>
                            <span className="ms-2 font-mono text-2xs text-ink-subtle">
                              {r.recipe_code}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-ink-muted">{r.branch_name || '—'}</td>
                          <td className="px-3 py-2.5">
                            <CoverageBar filled={r.spec_coverage.filled} total={r.spec_coverage.total} />
                          </td>
                          <td className="tnum px-3 py-2.5 text-end font-mono text-ink-muted">
                            {r.portion_weight_g ? `${r.portion_weight_g} g` : '—'}
                          </td>
                          <td className="tnum px-3 py-2.5 text-end font-mono text-ink-muted">
                            {r.serving_temp_c ? `${r.serving_temp_c} °C` : '—'}
                          </td>
                          <td className="tnum px-3 py-2.5 text-end font-mono text-ink-muted">
                            {r.has_standard ? `${r.taste_axis_count}/8` : '—'}
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="flex flex-col items-end gap-0.5">
                              <StatusPill r={r} />
                              {r.is_approved && r.approval_date && (
                                <span className="text-2xs text-ink-subtle">
                                  {shortDate(r.approval_date, locale)}
                                </span>
                              )}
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
                      to={`/standards/${r.id}`}
                      className="block rounded-card border border-hairline bg-surface p-3.5 transition-colors active:bg-surface-sunken"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <BiName en={r.name_en} ar={r.name_ar} className="font-medium" />
                        <StatusPill r={r} />
                      </div>
                      <div className="mt-2 flex items-center justify-between text-[13px]">
                        <span className="text-ink-subtle">
                          {[r.branch_name, r.recipe_code && `#${r.recipe_code}`].filter(Boolean).join(' · ')}
                        </span>
                        <CoverageBar
                          filled={r.spec_coverage.filled}
                          total={r.spec_coverage.total}
                        />
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
              {hasMore && <div ref={sentinel} className="h-16" aria-hidden />}
            </>
          )}
        </>
      )}
    </Page>
  )
}

function CoverageBar({ filled, total }: { filled: number; total: number }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="flex gap-0.5" aria-hidden>
        {Array.from({ length: total }).map((_, i) => (
          <span
            key={i}
            className={
              'h-1.5 w-4 rounded-full ' + (i < filled ? 'bg-accent' : 'bg-surface-sunken')
            }
          />
        ))}
      </span>
      <span className="tnum text-2xs text-ink-subtle">
        {filled}/{total}
      </span>
    </span>
  )
}

function ListSkeleton() {
  return (
    <>
      <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-3">
        {Array.from({ length: 3 }).map((_, i) => (
          <Skeleton key={i} className="h-20" />
        ))}
      </div>
      <Card className="overflow-hidden">
        {Array.from({ length: 8 }).map((_, i) => (
          <div
            key={i}
            className="flex items-center gap-4 border-b border-hairline px-4 py-3 last:border-0"
          >
            <Skeleton className="h-4 w-48" />
            <Skeleton className="h-4 w-16" />
            <Skeleton className="ms-auto h-4 w-20" />
          </div>
        ))}
      </Card>
    </>
  )
}
