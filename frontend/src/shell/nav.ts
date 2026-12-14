import type { IconName } from '@/components/Icon'
import type { MessageKey } from '@/i18n/messages'
import type { CapabilityCode } from '@/types/access'

export interface NavItem {
  to: string
  labelKey: MessageKey
  icon: IconName
  /** false → routes to the "next release" placeholder */
  ready: boolean
  /** hidden unless the user has this capability (or is superuser) */
  capability?: CapabilityCode
}

export interface NavSection {
  labelKey: MessageKey
  items: NavItem[]
}

export const NAV: NavSection[] = [
  {
    labelKey: 'nav.section.recipes',
    items: [
      { to: '/', labelKey: 'nav.dashboard', icon: 'dashboard', ready: true, capability: 'dashboard.view' },
      { to: '/kitchen', labelKey: 'nav.kitchen', icon: 'store', ready: true },
      { to: '/recipes/dishes', labelKey: 'nav.dishes', icon: 'dish', ready: true, capability: 'dish.view' },
      { to: '/recipes/production', labelKey: 'nav.production', icon: 'production', ready: true, capability: 'production.view' },
      { to: '/standards', labelKey: 'nav.standards', icon: 'standards', ready: true, capability: 'standard.view' },
    ],
  },
  {
    labelKey: 'nav.section.operations',
    items: [
      { to: '/menus', labelKey: 'nav.menus', icon: 'menu', ready: true, capability: 'menu.view' },
      { to: '/inventory', labelKey: 'nav.inventory', icon: 'inventory', ready: true, capability: 'inventory.view' },
      { to: '/recipe-changes', labelKey: 'nav.recipeChanges', icon: 'history', ready: true, capability: 'recipe.history' },
      { to: '/activity', labelKey: 'nav.activity', icon: 'activity', ready: true, capability: 'activity.view' },
      { to: '/documents', labelKey: 'nav.documents', icon: 'documents', ready: true, capability: 'document.export' },
      { to: '/pos', labelKey: 'nav.pos', icon: 'pos', ready: true, capability: 'pos.manage' },
    ],
  },
  {
    labelKey: 'nav.section.admin',
    items: [
      { to: '/admin/users', labelKey: 'nav.users', icon: 'users', ready: true, capability: 'admin.users' },
      { to: '/admin/roles', labelKey: 'nav.roles', icon: 'shield', ready: true, capability: 'admin.roles' },
      { to: '/admin/branches', labelKey: 'nav.branches', icon: 'store', ready: true, capability: 'admin.branches' },
      { to: '/admin/prep-kitchens', labelKey: 'nav.prepKitchens', icon: 'production', ready: true, capability: 'admin.prep_kitchens' },
    ],
  },
]

/**
 * Flat list for the mobile bottom bar — four primary destinations plus a
 * "More" tab that opens the full nav (`/more`). The bar is the only nav on
 * screens below `lg`, where the Sidebar is hidden, so everything in NAV that
 * isn't here has to stay reachable through More.
 */
export const BOTTOM_NAV: NavItem[] = [
  { to: '/', labelKey: 'nav.dashboard', icon: 'dashboard', ready: true, capability: 'dashboard.view' },
  { to: '/kitchen', labelKey: 'nav.kitchen', icon: 'store', ready: true },
  { to: '/recipes/dishes', labelKey: 'kitchen.tab.dishes', icon: 'dish', ready: true, capability: 'dish.view' },
  { to: '/recipes/production', labelKey: 'kitchen.tab.production', icon: 'production', ready: true, capability: 'production.view' },
  { to: '/more', labelKey: 'nav.more', icon: 'more', ready: true },
]
