import { fireEvent, render, screen, within } from '@testing-library/react'
import { Link, MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { I18nProvider } from '@/i18n'
import { clearStickyParams } from '@/lib/stickyStorage'
import { DishListPage } from './DishListPage'

const dish = (id: string, branch: string, category: string, extra = {}) => ({
  id,
  name_en: `${branch} ${id}`,
  name_ar: '',
  recipe_code: '',
  branch_name: branch,
  category: `${branch}-${category}`,
  category_name: category,
  section_name: null,
  selling_price: '2.000',
  cost: '0.400',
  image_url: '',
  rating: null,
  rating_status: '',
  version: 1,
  ...extra,
})
const DISHES = [
  dish('a', 'Dine', 'Mizze'),
  dish('b', 'Luma', 'Ceviche', { cost: '1.900' }),
  dish('c', 'Luma', 'Arroz'),
]

vi.mock('@/auth/AuthProvider', () => ({ useAuth: () => ({ can: () => true }) }))
vi.mock('@/components/Toast', () => ({ useToast: () => ({}) }))
vi.mock('./BranchFoodCostStrip', () => ({ BranchFoodCostStrip: () => null }))
vi.mock('@/lib/queries', () => ({
  useDishRecipes: () => ({ data: DISHES, isLoading: false, isError: false, refetch: vi.fn() }),
  useReference: () => ({
    data: {
      branches: [
        { id: '1', name_en: 'Dine', name_ar: '', sort_order: 1 },
        { id: '2', name_en: 'Luma', name_ar: '', sort_order: 2 },
      ],
      categories: [],
    },
  }),
}))

function Address() {
  return <output>{useLocation().search}</output>
}

function renderAt(url: string) {
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[url]}>
        <Address />
        <Link to="/recipes/dishes">nav</Link>
        <Routes>
          <Route path="/recipes/dishes" element={<DishListPage />} />
          <Route path="/recipes/dishes/:id" element={<p>one dish</p>} />
        </Routes>
      </MemoryRouter>
    </I18nProvider>,
  )
}
const categories = () => screen.queryByRole('group', { name: 'Category' })
const pickBranch = (name: string) =>
  fireEvent.change(screen.getAllByLabelText('Branch').find((e) => e.tagName === 'SELECT')!, {
    target: { value: name },
  })
const rows = () => within(screen.getByRole('table')).getAllByRole('row').slice(1).map((r) => r.textContent)

describe('DishListPage filters', () => {
  beforeEach(clearStickyParams)

  it('offers categories only once a branch is picked, and only that branch’s', () => {
    renderAt('/recipes/dishes')
    expect(categories()).toBeNull()

    pickBranch('Luma')
    const group = within(categories()!)
    expect(group.getByRole('button', { name: /Ceviche/ })).toBeInTheDocument()
    expect(group.queryByRole('button', { name: /Mizze/ })).toBeNull()

    fireEvent.click(group.getByRole('button', { name: /Arroz/ }))
    expect(rows()).toHaveLength(1)
    // another branch starts from all of its categories
    pickBranch('Dine')
    expect(rows()).toEqual([expect.stringContaining('Dine a')])
  })

  it('is still on Luma after opening a dish and coming back to the plain list address', () => {
    renderAt('/recipes/dishes')
    pickBranch('Luma')
    fireEvent.click(screen.getAllByRole('link', { name: 'Luma b' })[0])
    expect(screen.getByText('one dish')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('link', { name: 'nav' }))
    expect(rows()).toHaveLength(2)
    expect(screen.getByRole('status')).toHaveTextContent('?branch=Luma')

    // the nav link, pressed on the list itself, clears the filters
    fireEvent.click(screen.getByRole('link', { name: 'nav' }))
    expect(rows()).toHaveLength(3)
  })

  it('lets an address with its own filter win over the remembered one', () => {
    const first = renderAt('/recipes/dishes?branch=Dine')
    first.unmount()
    renderAt('/recipes/dishes?show=over')
    expect(rows()).toEqual([expect.stringContaining('Luma b')])
  })

  it('sorts by food cost, highest first', () => {
    renderAt('/recipes/dishes')
    fireEvent.click(screen.getByRole('button', { name: 'Food cost' }))
    expect(rows()[0]).toContain('Luma b')
    expect(screen.getByRole('columnheader', { name: 'Food cost' })).toHaveAttribute('aria-sort', 'descending')
  })
})
