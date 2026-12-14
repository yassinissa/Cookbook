import { useState, type ReactNode } from 'react'

import { Icon } from './Icon'
import { Input, Select } from './Input'
import { FilterSheet, FilterTrigger, SegmentedButtons } from './Page'
import { useSearchParamInput } from '@/lib/useSearchParamInput'
import { cn } from '@/lib/cn'
import { useI18n } from '@/i18n'

export interface FilterOption {
  value: string
  label: string
}

/** Search + filters above a list. Filters sit inline from `lg` up and move into
 *  a sheet below it. The search box keeps its own width — filters wrap under
 *  each other, never over it. */
export function ListToolbar({
  search,
  onSearch,
  placeholder,
  activeCount,
  onClear,
  children,
}: {
  search: string
  onSearch: (v: string) => void
  placeholder: string
  activeCount: number
  onClear: () => void
  children?: ReactNode
}) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  return (
    <div className="mb-4 flex items-start gap-x-6 gap-y-3">
      <SearchInput
        value={search}
        onChange={onSearch}
        placeholder={placeholder}
        className="min-w-0 flex-1 lg:w-72 lg:flex-none"
      />
      {children && (
        <>
          <FilterTrigger onClick={() => setOpen(true)} activeCount={activeCount} className="flex-none" />
          <div className="hidden min-h-[40px] min-w-0 flex-1 flex-wrap items-center justify-end gap-x-5 gap-y-2 lg:flex">
            {children}
            {activeCount > 0 && (
              <button
                type="button"
                onClick={onClear}
                className="h-8 rounded-md px-2 text-[13px] font-medium text-accent-ink hover:bg-accent-subtle"
              >
                {t('action.clearFilters')}
              </button>
            )}
          </div>
          <FilterSheet
            open={open}
            onClose={() => setOpen(false)}
            onClear={onClear}
            activeCount={activeCount}
          >
            {children}
          </FilterSheet>
        </>
      )}
    </div>
  )
}

/** Search box with its own clear button; the value is committed when typing pauses. */
export function SearchInput({
  value,
  onChange,
  placeholder,
  className,
}: {
  value: string
  onChange: (v: string) => void
  placeholder: string
  className?: string
}) {
  const { t } = useI18n()
  const [text, setText] = useSearchParamInput(value, onChange, 150)
  return (
    <div className={cn('relative', className)}>
      <span className="pointer-events-none absolute start-2.5 top-1/2 -translate-y-1/2 text-ink-subtle">
        <Icon name="search" size={15} />
      </span>
      <Input
        className="pe-10 ps-8"
        placeholder={placeholder}
        aria-label={placeholder}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {text && (
        <button
          type="button"
          onClick={() => setText('')}
          aria-label={t('action.clearSearch')}
          className="absolute end-0 top-0 flex h-10 w-10 items-center justify-center rounded-lg text-ink-subtle hover:text-ink"
        >
          <Icon name="close" size={14} />
        </button>
      )}
    </div>
  )
}

const fieldRow = 'flex flex-col gap-1.5 lg:flex-row lg:items-center lg:gap-2'
const fieldLabel = 'flex-none text-2xs font-semibold uppercase tracking-wide text-ink-subtle'

/** Filter with a handful of fixed values. */
export function FilterButtons({
  label,
  value,
  onChange,
  options,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  options: FilterOption[]
}) {
  return (
    <div className={fieldRow}>
      <span className={fieldLabel}>{label}</span>
      <SegmentedButtons options={options} value={value} onChange={onChange} label={label} />
    </div>
  )
}

/** Filter whose list of values grows with the data. */
export function FilterSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  options: FilterOption[]
}) {
  return (
    <label className={fieldRow}>
      <span className={fieldLabel}>{label}</span>
      <Select
        className="w-full lg:h-8 lg:w-auto lg:py-0 lg:text-sm"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </Select>
    </label>
  )
}

/** One-tap chips with counts. One swipeable line on a phone, wrapping from `md`. */
export function ChipRow({
  label,
  value,
  onChange,
  options,
  className,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  options: (FilterOption & { count?: number })[]
  className?: string
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn(
        '-mx-4 flex gap-1.5 overflow-x-auto px-4 py-1 sm:-mx-6 sm:px-6 md:mx-0 md:flex-wrap md:overflow-visible md:px-0',
        className,
      )}
    >
      {options.map((o) => {
        const active = o.value === value
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(o.value)}
            className={cn(
              'inline-flex h-10 flex-none items-center gap-1.5 whitespace-nowrap rounded-full border px-3.5 text-[13px] font-medium transition-colors lg:h-8 lg:px-3',
              'focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--focus)]',
              active
                ? 'border-accent bg-accent text-accent-on'
                : 'border-hairline-strong bg-surface text-ink-muted hover:bg-surface-sunken',
            )}
          >
            {o.label}
            {o.count != null && (
              <span className={cn('tnum text-2xs', active ? 'text-accent-on' : 'text-ink-subtle')}>
                {o.count}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
