import { lazy, Suspense, type ComponentType, type ReactElement } from 'react'
import { Navigate, createBrowserRouter } from 'react-router-dom'

import { RequireAuth, RequireCapability } from '@/auth/guards'
import type { CapabilityCode } from '@/types/access'
import { AppShell } from '@/shell/AppShell'
import { LoginPage } from '@/features/auth/LoginPage'
import { RouteError } from '@/app/RouteError'

const cap = (c: CapabilityCode, element: ReactElement) => ({
  element: <RequireCapability cap={c}>{element}</RequireCapability>,
})

// Each screen downloads when it is first opened (the service worker then keeps
// them all), so signing in doesn't wait for the editors and print tools — and a
// customer on the public menu gets only that. AppShell shows the placeholder.
function page<K extends string>(load: () => Promise<Record<K, ComponentType>>, name: K) {
  return lazy(() => load().then((m) => ({ default: m[name] })))
}
const PublicMenuPage = page(() => import('@/features/menus/PublicMenuPage'), 'PublicMenuPage')
const DashboardPage = page(() => import('@/features/dashboard/DashboardPage'), 'DashboardPage')
const KitchenPage = page(() => import('@/features/kitchen/KitchenPage'), 'KitchenPage')
const KitchenDishPage = page(() => import('@/features/kitchen/KitchenDishPage'), 'KitchenDishPage')
const KitchenProductionPage = page(() => import('@/features/kitchen/KitchenProductionPage'), 'KitchenProductionPage')
const DishListPage = page(() => import('@/features/dishes/DishListPage'), 'DishListPage')
const DishEditorPage = page(() => import('@/features/dishes/DishEditorPage'), 'DishEditorPage')
const DishDetailPage = page(() => import('@/features/dishes/DishDetailPage'), 'DishDetailPage')
const PlatingEditorPage = page(() => import('@/features/dishes/PlatingEditorPage'), 'PlatingEditorPage')
const ProductionListPage = page(() => import('@/features/production/ProductionListPage'), 'ProductionListPage')
const ProductionEditorPage = page(() => import('@/features/production/ProductionEditorPage'), 'ProductionEditorPage')
const ProductionDetailPage = page(() => import('@/features/production/ProductionDetailPage'), 'ProductionDetailPage')
const StandardsListPage = page(() => import('@/features/standards/StandardsListPage'), 'StandardsListPage')
const StandardDetailPage = page(() => import('@/features/standards/StandardDetailPage'), 'StandardDetailPage')
const StandardEditorPage = page(() => import('@/features/standards/StandardEditorPage'), 'StandardEditorPage')
const ActivityPage = page(() => import('@/features/activity/ActivityPage'), 'ActivityPage')
const RecipeChangesPage = page(() => import('@/features/changes/RecipeChangesPage'), 'RecipeChangesPage')
const MenuListPage = page(() => import('@/features/menus/MenuListPage'), 'MenuListPage')
const MenuDetailPage = page(() => import('@/features/menus/MenuDetailPage'), 'MenuDetailPage')
const UsersPage = page(() => import('@/features/admin/UsersPage'), 'UsersPage')
const RolesPage = page(() => import('@/features/admin/RolesPage'), 'RolesPage')
const BranchesPage = page(() => import('@/features/admin/BranchesPage'), 'BranchesPage')
const PrepKitchensPage = page(() => import('@/features/admin/PrepKitchensPage'), 'PrepKitchensPage')
const MorePage = page(() => import('@/features/more/MorePage'), 'MorePage')
const InventoryListPage = page(() => import('@/features/inventory/InventoryListPage'), 'InventoryListPage')
const LabelSheetPage = page(() => import('@/features/labels/LabelSheetPage'), 'LabelSheetPage')
const SettingsPage = page(() => import('@/features/settings/SettingsPage'), 'SettingsPage')
const ModifiersPage = page(() => import('@/features/pos/ModifiersPage'), 'ModifiersPage')
const DocumentsHubPage = page(() => import('@/features/documents/DocumentsHubPage'), 'DocumentsHubPage')
const RecipeCardPage = page(() => import('@/features/documents/RecipeCardPage'), 'RecipeCardPage')
const StationPackPage = page(() => import('@/features/documents/StationPackPage'), 'StationPackPage')
const PrepBookPage = page(() => import('@/features/documents/PrepBookPage'), 'PrepBookPage')
const ScoreSheetPage = page(() => import('@/features/documents/ScoreSheetPage'), 'ScoreSheetPage')

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    path: '/m/:slug',
    element: (
      <Suspense fallback={null}>
        <PublicMenuPage />
      </Suspense>
    ),
  },
  {
    element: <RequireAuth />,
    errorElement: <RouteError />,
    children: [
      {
        element: <AppShell />,
        children: [
          { path: '/', ...cap('dashboard.view', <DashboardPage />) },

          { path: '/kitchen', element: <KitchenPage /> },
          { path: '/kitchen/dishes/:id', ...cap('dish.view', <KitchenDishPage />) },
          { path: '/kitchen/production/:id', ...cap('production.view', <KitchenProductionPage />) },

          { path: '/recipes/dishes', ...cap('dish.view', <DishListPage />) },
          { path: '/recipes/dishes/new', ...cap('dish.edit', <DishEditorPage />) },
          { path: '/recipes/dishes/:id', ...cap('dish.view', <DishDetailPage />) },
          { path: '/recipes/dishes/:id/edit', ...cap('dish.edit', <DishEditorPage />) },
          { path: '/recipes/dishes/:id/plating', ...cap('standard.edit', <PlatingEditorPage />) },

          { path: '/menus', ...cap('menu.view', <MenuListPage />) },
          { path: '/menus/:branchId', ...cap('menu.view', <MenuDetailPage />) },

          { path: '/admin/users', ...cap('admin.users', <UsersPage />) },
          { path: '/admin/roles', ...cap('admin.roles', <RolesPage />) },
          { path: '/admin/branches', ...cap('admin.branches', <BranchesPage />) },
          { path: '/admin/prep-kitchens', ...cap('admin.prep_kitchens', <PrepKitchensPage />) },

          { path: '/more', element: <MorePage /> },
          { path: '/settings', element: <SettingsPage /> },

          { path: '/recipes/production', ...cap('production.view', <ProductionListPage />) },
          { path: '/recipes/production/new', ...cap('production.edit', <ProductionEditorPage />) },
          { path: '/recipes/production/:id', ...cap('production.view', <ProductionDetailPage />) },
          { path: '/recipes/production/:id/edit', ...cap('production.edit', <ProductionEditorPage />) },
          { path: '/standards', ...cap('standard.view', <StandardsListPage />) },
          { path: '/standards/:dishId', ...cap('standard.view', <StandardDetailPage />) },
          { path: '/standards/:dishId/edit', ...cap('standard.edit', <StandardEditorPage />) },
          { path: '/inventory', ...cap('inventory.view', <InventoryListPage />) },
          { path: '/labels/:itemId', ...cap('inventory.view', <LabelSheetPage />) },
          { path: '/activity', ...cap('activity.view', <ActivityPage />) },
          { path: '/recipe-changes', ...cap('recipe.history', <RecipeChangesPage />) },
          { path: '/documents', ...cap('document.export', <DocumentsHubPage />) },
          { path: '/documents/recipe-card', ...cap('document.export', <RecipeCardPage />) },
          { path: '/documents/station-pack', ...cap('document.export', <StationPackPage />) },
          { path: '/documents/prep-book', ...cap('document.export', <PrepBookPage />) },
          { path: '/documents/scoresheet', ...cap('document.export', <ScoreSheetPage />) },
          { path: '/pos', ...cap('pos.manage', <ModifiersPage />) },

          { path: '*', element: <Navigate to="/" replace /> },
        ],
      },
    ],
  },
])
