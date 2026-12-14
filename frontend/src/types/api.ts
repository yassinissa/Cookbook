/* Shapes returned by the Cookbook API — mirror the DRF serializers. */

export type ID = string

export interface Paginated<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

/* ── reference data ──────────────────────────────────────────────────── */
export interface MenuCategory {
  id: ID
  name: string
  name_ar: string
  menu_title_ar: string
  sort_order: number
  /** brands with their own list; empty = offered to brands without one */
  branch_ids?: ID[]
}
export interface Branch {
  id: ID
  name_en: string
  name_ar: string
  slug: string
  sort_order: number
  /** false = labour left out of every recipe cost of this brand */
  labor_cost_enabled?: boolean
  /** the brand's own lists; empty = it uses the shared (unassigned) items */
  category_ids?: ID[]
  section_ids?: ID[]
}
export interface Section {
  id: ID
  name: string
  avg_monthly_salary: string | null
  branch_ids?: ID[]
}
export interface Approver {
  id: ID
  name: string
}
export interface Allergen {
  id: ID
  name: string
}
export interface ServiceStyle {
  id: ID
  name: string
}
export interface UnitScale {
  id: ID
  code: string
  description: string
  dimension: string
  factor_to_canonical: string
}
export interface TasteDescriptor {
  id: ID
  category: string
  value: string
}

export interface PrepKitchen {
  id: ID
  name_en: string
  name_ar: string
  code: string
  sort_order: number
  inventory_store_id: string
}

export interface ReferenceData {
  categories: MenuCategory[]
  branches: Branch[]
  prepKitchens: PrepKitchen[]
  sections: Section[]
  approvers: Approver[]
  allergens: Allergen[]
  serviceStyles: ServiceStyle[]
  units: UnitScale[]
  tasteDescriptors: TasteDescriptor[]
}

/* ── costing breakdown (JSON stored on the recipe) ───────────────────── */
export type LineStatus = 'ok' | 'no_price' | 'no_conversion' | 'unknown_sku'

export interface CostLine {
  sku: string
  quantity: string | null
  unit: string
  amount: string | null
  status: LineStatus
  detail: string
}
/** POST /cookbook/cost-preview/ — unsaved rows costed live, with the working. */
export interface CostPreviewLine extends CostLine {
  price: { per_unit: string; unit: string; source: 'cookbook' | 'inventory' } | null
  base_qty: string | null
  conversion: { text: string; source: 'item' | 'standard' } | null
  stock: { unit: string; qty: string | null; problem: string | null } | null
}
export interface CostPreview {
  lines: CostPreviewLine[]
  items: string
  waste: string
  per_serving: string
  inventory_reachable: boolean
}
export interface CostIssue {
  sku: string
  status: LineStatus
  detail: string
}
export interface PricingScenario {
  markup: number
  price: string | null
  cost_pct: string | null
}
export interface CostBreakdown {
  items: string | null
  waste: string | null
  labor: string | null
  per_serving: string | null
  food_cost_pct: string | null
  revenue_pct: string | null
  cost_per_unit: string | null
  scenarios: PricingScenario[]
  lines: CostLine[]
  issues: CostIssue[]
}

/* ── nutrition + allergens ──────────────────────────────────────────── */
export interface NutritionRollup {
  calories?: string
  fat_g?: string
  saturated_fat_g?: string
  trans_fat_g?: string
  cholesterol_mg?: string
  sodium_mg?: string
  carbs_g?: string
  fibers_g?: string
  sugars_g?: string
  added_sugars_g?: string
  protein_g?: string
  _coverage?: { covered: number; total: number }
}
export interface AllergenRollup {
  all: string[]
  from_ingredients: { sku: string; name: string; allergens: string[] }[]
  dish: string[]
}

/* Per-SKU Cookbook-local supplements — the source the dish roll-ups above
 * are computed from. Edited on the Inventory Items screen. */
export const NUTRIENT_KEYS = [
  'calories',
  'fat_g',
  'saturated_fat_g',
  'trans_fat_g',
  'cholesterol_mg',
  'sodium_mg',
  'carbs_g',
  'fibers_g',
  'sugars_g',
  'added_sugars_g',
  'protein_g',
] as const
export type NutrientKey = (typeof NUTRIENT_KEYS)[number]

export interface ItemNutrition {
  id: ID
  item_sku: string
  unit_scale: ID
  unit_scale_detail?: UnitScale | null
  calories: string
  fat_g: string
  protein_g: string
  saturated_fat_g: string
  trans_fat_g: string
  cholesterol_mg: string
  sodium_mg: string
  carbs_g: string
  fibers_g: string
  sugars_g: string
  added_sugars_g: string
  verification_notes: string
  updated_at: string
}

export interface ItemConversionLine {
  id?: ID
  label: string /* "1 Tbs", "1/4 Cup", "1 Piece" */
  quantity: string /* amount of `unit` one `label` equals */
  unit: ID /* g | ml */
  unit_detail?: UnitScale | null
  gram_equivalent?: string | null
}

export interface ItemConversion {
  id: ID
  item_sku: string
  allergens: ID[]
  allergens_detail?: Allergen[]
  lines: ItemConversionLine[]
  grams_per_piece: string | null
  pieces_per_pack: string | null
  pieces_per_kg: string | null
  pieces_or_pack_per_box: string | null
  base_unit?: ID | null
  base_unit_detail?: UnitScale | null
  cost_per_base_unit?: string | null
  /** "1 <order_unit> = <pack_qty> <base_unit>" — when order_unit is the
      item's inventory stock unit, this is what one stock unit holds */
  order_unit?: string
  order_cost?: string | null
  pack_qty?: string | null
  updated_at: string
}

export interface DigestSubscription {
  /** true once the user can see costing figures — otherwise the digest has nothing to send */
  enrolled: boolean
  cadence: 'weekly' | 'off'
  last_sent_at: string | null
}

export type StorageBand = '' | 'dry' | 'chilled' | 'frozen'

export interface ItemStorage {
  id: ID
  item_sku: string
  storage_band: StorageBand
  storage_band_display: string
  shelf_life_hours: number | null
  opened_shelf_life_hours: number | null
  storage_instructions_en: string
  storage_instructions_ar: string
  label_notes_en: string
  label_notes_ar: string
  updated_at: string
}

/* ── recipes ───────────────────────────────────────────────────────── */
export type RatingStatus = '' | 'ok' | 'attention' | 'fix'

export interface IngredientLine {
  id?: ID
  order?: number
  item_sku: string
  item_name_snapshot: string
  prep_note: string
  quantity: string
  unit: ID | null
  unit_detail?: UnitScale | null
  // Production-recipe ingredients only.
  alt_item_sku?: string
  alt_item_name_snapshot?: string
}
export interface StepLine {
  id?: ID
  step_number: number
  instruction: string
}

export interface DishRecipeListItem {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  branch_ref: ID | null
  branch_name: string
  category: ID | null
  category_name: string | null
  section: ID | null
  section_name: string | null
  pos_item_name: string
  selling_price: string | null
  cost: string
  image_url: string
  rating: string | null
  rating_status: RatingStatus
  has_standard: boolean
  is_published: boolean
  version: number
  is_current: boolean
  ingredient_count: number
  /** some ingredient line could not be costed */
  has_uncosted_lines?: boolean
  created_at: string
}

export interface DishRecipeDetail {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  revision: string
  revision_date: string | null
  branch_ref: ID | null
  branch_name: string
  category: MenuCategory | null
  section: Section | null
  service_style: ServiceStyle | null
  allergens: Allergen[]
  allergen_rollup: AllergenRollup
  pos_item_name: string
  selling_price: string | null
  rating: string | null
  rating_status: RatingStatus
  rating_date: string | null
  taste_profile: string
  image_url: string
  prep_time_minutes: number | null
  expected_waste_pct: string
  include_labor_cost: boolean
  labor_cost: string
  cost: string
  cost_breakdown: CostBreakdown | Record<string, never>
  nutrition: NutritionRollup | Record<string, never>
  food_cost_pct: string | null
  approved_by: Approver | null
  qa_approved_by: Approver | null
  approved_at: string | null
  notes: string
  version: number
  is_current: boolean
  ingredients: IngredientLine[]
  steps: StepLine[]
  standard: DishStandard | null
  price_history: { id: ID; cost: string; selling_price: string | null; created_at: string }[]
  activity_log: ActivityLogEntry[]
  inventory_recipe_id: string
  published_at: string | null
  publish_error: string
  publish_stale: boolean
  created_at: string
  updated_at: string
  _warnings?: string[]
  _publish?: PublishResult
}

export interface PublishResult {
  inventory_recipe_id: string
  published_at: string
  warnings: string[]
}

export interface ActivityLogEntry {
  id: ID
  action_type: string
  action_type_display: string
  description: string
  changed_by: string
  created_at: string
}

export interface DishStandard {
  id?: ID
  service_style: string
  branch_applicability: string
  portion_weight_g: string | null
  portion_tolerance_g: string | null
  serving_temp_c: string | null
  temp_tolerance_c: string | null
  holding_time_minutes: number | null
  appearance: string
  color: string
  aroma: string
  texture: string
  presentation: string
  primary_flavor: string
  secondary_flavor: string
  aftertaste: string
  mouthfeel: string
  freshness_standard: string
  critical_defects_not_allowed: string
  qa_approved_by?: ID | null
  approval_date?: string | null
  [k: string]: string | number | null | undefined
}

/* ── production recipes (prep kitchen) ──────────────────────────────── */
export interface ProductionRecipeListItem {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  prep_kitchen: string
  prep_kitchen_ref: ID | null
  prep_kitchen_name: string | null
  kind?: 'prep_kitchen' | 'branch_prep'
  branch_ref?: ID | null
  branch_name?: string | null
  section: ID | null
  section_name: string | null
  output_item_sku: string
  output_qty: string
  output_unit: ID | null
  output_unit_code: string | null
  cost: string
  version: number
  is_current: boolean
  is_published: boolean
  ingredient_count: number
  created_at: string
}

export interface ProductionCostHistoryRow {
  id: ID
  cost: string
  output_qty: string
  created_at: string
}

export interface ProductionRecipeDetail {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  revision: string
  revision_date: string | null
  prep_kitchen: string
  prep_kitchen_ref: ID | null
  kind?: 'prep_kitchen' | 'branch_prep'
  branch_ref?: ID | null
  section: Section | null
  output_item_sku: string
  output_qty: string
  output_unit: UnitScale | null
  prep_time_minutes: number | null
  expected_waste_pct: string
  include_labor_cost: boolean
  labor_cost: string
  cost: string
  cost_breakdown: CostBreakdown | Record<string, never>
  nutrition: NutritionRollup | Record<string, never>
  cost_per_unit: string | null
  approved_by: Approver | null
  qa_approved_by: Approver | null
  approved_at: string | null
  notes: string
  version: number
  is_current: boolean
  ingredients: IngredientLine[]
  steps: StepLine[]
  cost_history: ProductionCostHistoryRow[]
  activity_log: ActivityLogEntry[]
  inventory_recipe_id: string
  published_at: string | null
  publish_error: string
  publish_stale: boolean
  created_at: string
  updated_at: string
  _warnings?: string[]
  _publish?: PublishResult
}

/* ── QA/QC standards (standalone screen) ────────────────────────────── */
export interface SpecCoverage {
  filled: number
  total: number
}

export interface DishStandardListItem {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  branch_ref: ID | null
  branch_name: string
  category: ID | null
  category_name: string | null
  rating_status: RatingStatus
  has_standard: boolean
  is_approved: boolean
  qa_approved_by_name: string | null
  approval_date: string | null
  portion_weight_g: string | null
  serving_temp_c: string | null
  holding_time_minutes: number | null
  taste_axis_count: number
  spec_coverage: SpecCoverage
  needs_review: boolean
}

export interface DishStandardDetail {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  revision: string
  branch_ref: ID | null
  branch_name: string
  category: string | null
  section: string | null
  image_url: string
  rating: string | null
  rating_status: RatingStatus
  taste_profile: string
  version: number
  standard: DishStandard | null
  spec_coverage: SpecCoverage
  needs_review: boolean
  qa_approved_by: Approver | null
  updated_at: string
  _warnings?: string[]
}

/* ── plating guide ─────────────────────────────────────────────────── */

export interface PlatingPin {
  n: number
  /** 0–1 fraction of the image width / height */
  x: number
  y: number
  label_en: string
  label_ar: string
}

export interface PlatingImage {
  id: ID
  image_url: string
  caption_en: string
  caption_ar: string
  sort_order: number
  pins: PlatingPin[]
}

export interface PlatingGuide {
  plate_spec: string
  garnish_spec_en: string
  garnish_spec_ar: string
  build_notes_en: string
  build_notes_ar: string
  common_errors_en: string
  common_errors_ar: string
  pickup_window_seconds: number | null
  updated_by: Approver | null
  approved_by: Approver | null
  images: PlatingImage[]
  created_at: string
  updated_at: string
}

export interface PlatingGuideListItem {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  branch_ref: ID | null
  category: ID | null
  category_name: string | null
  has_plating: boolean
  image_count: number
  pin_count: number
  plate_spec: string
  pickup_window_seconds: number | null
}

export interface PlatingGuideDetail {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  revision: string
  branch_ref: ID | null
  category: string | null
  section: string | null
  image_url: string
  version: number
  plating: PlatingGuide | null
  updated_at: string
}

/** One entry in the write payload's `images` list. */
export interface PlatingImageInput {
  id?: ID
  image_data?: string
  caption_en: string
  caption_ar: string
  sort_order: number
  pins: PlatingPin[]
}

export interface PlatingGuideInput {
  plate_spec: string
  garnish_spec_en: string
  garnish_spec_ar: string
  build_notes_en: string
  build_notes_ar: string
  common_errors_en: string
  common_errors_ar: string
  pickup_window_seconds: string
  images: PlatingImageInput[]
}

/* ── activity & history feed ────────────────────────────────────────── */
/** What part of the system an action touched. dish / production are recipe
 *  logs; the rest come from the system-wide log (items, menus, POS, admin). */
export type ActivityKind = 'dish' | 'production' | 'item' | 'menu' | 'pos' | 'admin' | 'auth' | 'system'

export interface ActivityEntry {
  id: ID
  kind: ActivityKind
  kind_display?: string
  action: string
  action_display: string
  description: string
  /** dish_recipe, item_conversion, menu_period, user … */
  subject_type?: string
  subject_type_display?: string
  /** `recipe_*` carry the subject, whatever it is (a recipe, an item SKU, a menu …) */
  recipe_id: ID
  recipe_name: string
  recipe_name_ar: string
  recipe_code: string
  /** null once the subject is gone (a delete) or has no screen of its own */
  recipe_path: string | null
  scope_name: string | null
  changed_by: string | null
  created_at: string
  changes?: RecipeChangeSet | null
}

export interface ActivityActionOption {
  value: string
  label: string
}

export interface ActivityFeed {
  count: number
  page: number
  page_size: number
  num_pages: number
  results: ActivityEntry[]
  actors: string[]
  kinds?: ActivityActionOption[]
  action_types: ActivityActionOption[]
}

export interface ActivityQuery {
  page?: number
  kind?: string
  action?: string
  actor?: string
  recipe?: string
  q?: string
  date_from?: string
  date_to?: string
}

/* ── version history ────────────────────────────────────────────────── */
export interface VersionSummary {
  fields_changed: string[]
  ingredients_added: number
  ingredients_removed: number
  ingredients_changed: number
  steps_added: number
  steps_removed: number
  steps_changed?: number
}
export interface VersionRow {
  id: ID
  version: number
  is_current: boolean
  is_viewed: boolean
  revision: string
  revision_date: string | null
  cost: string
  selling_price: string | null
  output_qty: string | null
  created_at: string
  updated_at: string
  /** who made this version, from the change log (null for pre-log versions) */
  changed_by?: string | null
  changed_at?: string | null
  changes_from_previous: VersionSummary | null
}
/** An itemised before → after record: what one save (or one version step)
 *  changed. Side-record edits (QA standard, plating) carry `fields` only. */
export interface RecipeChangeSet {
  fields: { field: string; from: string | null; to: string | null }[]
  ingredients?: {
    added: IngredientSummary[]
    removed: IngredientSummary[]
    changed: { label: string; from: IngredientSummary; to: IngredientSummary; changed?: string[] }[]
    reordered?: boolean
  }
  steps?: {
    added: string[]
    removed: string[]
    changed?: { n: number; from: string; to: string }[]
    count_from: number
    count_to: number
  }
  allergens?: { added: string[]; removed: string[] }
}
export interface VersionDiff extends RecipeChangeSet {
  from: { id: ID; version: number }
  to: { id: ID; version: number }
}
export interface IngredientSummary {
  item_sku: string
  item_name_snapshot: string
  prep_note: string
  quantity: string
  unit: string | null
  alt_item_sku?: string
  alt_item_name_snapshot?: string
}

/* ── recipe change history ──────────────────────────────────────────── */
export interface RecipeChangeEntry extends ActivityEntry {
  /** always a live recipe here */
  recipe_path: string
  changed_by_name: string | null
  /** the recipe's version once this change was applied */
  version: number | null
  /** true → this change created that version; false → an adjustment */
  is_new_version: boolean
  changes: RecipeChangeSet | null
  /** rebuilt from archived snapshots (entry predates the itemised log) */
  changes_reconstructed: boolean
  summary: VersionSummary
}
export interface RecipeChangeFeed {
  count: number
  page: number
  page_size: number
  num_pages: number
  /** how many of the matching entries are new versions */
  versions: number
  results: RecipeChangeEntry[]
  actors: { username: string; name: string }[]
}
export interface RecipeChangeQuery {
  page?: number
  page_size?: number
  kind?: string
  type?: string
  actor?: string
  recipe?: string
  q?: string
  date_from?: string
  date_to?: string
  /** '1' → include publish / QA / plating events (per-recipe timeline) */
  all?: string
}

/* ── menus ─────────────────────────────────────────────────────────── */
export interface MenuListItem {
  id: ID
  branch: ID
  branch_detail: Branch
  name: string
  name_ar: string
  line_count: number
  last_snapshot_at: string | null
  is_active: boolean
  created_at: string
}
export interface MenuLine {
  id: ID
  dish: ID
  dish_name: string
  dish_name_ar: string
  recipe_code: string
  category: string | null
  category_ar: string
  category_order: number
  recipe_cost: string
  recipe_price: string | null
  rating: string | null
  rating_status: RatingStatus
  menu_price: string | null
  effective_price: string | null
  food_cost_pct: string | null
  pos_name: string
  image_url: string
  sort_order: number
  is_available: boolean
}
export interface MenuDetail extends MenuListItem {
  notes: string
  lines: MenuLine[]
}
export interface MenuSnapshotLine {
  id: ID
  dish_name: string
  recipe_code: string
  category: string
  cost: string
  menu_price: string | null
  food_cost_pct: string | null
}
export interface MenuSnapshot {
  id: ID
  label: string
  taken_by: string
  created_at: string
  lines: MenuSnapshotLine[]
}
export interface MenuTrendPoint {
  date: string
  label: string
  dishes: number
  total_cost: string
  total_price: string
  avg_food_cost_pct: string | null
  over_30: number
}
export interface MenuTrends {
  menu: string
  points: MenuTrendPoint[]
}

/* ── specials calendar ─────────────────────────────────────────────── */
export type MenuPeriodKind = 'seasonal' | 'daily_special' | 'event'
export type MenuPeriodOp = 'add' | 'remove' | 'reprice' | 'replace_photo' | 'replace_copy'

export interface MenuPeriodLine {
  id?: ID
  dish: ID
  dish_name?: string
  dish_name_ar?: string
  op: MenuPeriodOp
  op_display?: string
  menu_price: string | null
  image_url: string
  description_en: string
  description_ar: string
  pos_name: string
  sort_order: number
}
export interface MenuPeriod {
  id: ID
  menu: ID
  kind: MenuPeriodKind
  kind_display: string
  name_en: string
  name_ar: string
  starts_on: string
  ends_on: string | null
  /** bit 0 = Monday … bit 6 = Sunday; 127 = every day */
  weekday_mask: number
  is_live: boolean
  notes: string
  line_count: number
  lines: MenuPeriodLine[]
  created_at: string
  updated_at: string
}
export interface EffectiveMenuLine {
  dish_id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  category: string
  category_ar: string
  category_order: number
  price: string | null
  image_url: string
  description_en: string
  description_ar: string
  pos_name: string
  is_available: boolean
  rating: string | null
  rating_status: RatingStatus
  sort_order: number
  /** which layer last touched this line: 'base' | a MenuPeriodKind */
  source: 'base' | MenuPeriodKind
}
export interface EffectiveMenuCategory {
  name: string
  name_ar: string
  order: number
  items: EffectiveMenuLine[]
}
export interface EffectiveMenu {
  menu_id: ID
  branch: { id: ID; name_en: string; name_ar: string }
  on: string
  weekday: string
  periods: { id: ID; kind: MenuPeriodKind; name_en: string; name_ar: string }[]
  categories: EffectiveMenuCategory[]
  line_count: number
}

/* ── published editions + public menu (feature 4b) ─────────────────── */
export interface PublicMenuModifierOption {
  name_en: string
  name_ar: string
  price_delta: string
}
export interface PublicMenuModifier {
  name_en: string
  name_ar: string
  role: 'forced' | 'optional'
  selection: 'single' | 'multi'
  min: number
  max: number | null
  options: PublicMenuModifierOption[]
}
export interface PublicMenuItem {
  name_en: string
  name_ar: string
  description_en: string
  description_ar: string
  price: string | null
  image_url: string
  allergens: string[]
  calories: number | null
  /** absent on editions frozen before slice 3d */
  modifiers?: PublicMenuModifier[]
}
export interface PublicMenuCategory {
  name_en: string
  name_ar: string
  items: PublicMenuItem[]
}
export interface PublicMenu {
  branch: { name_en: string; name_ar: string; slug: string }
  effective_on: string
  generated_at: string
  period_names: { en: string; ar: string }[]
  categories: PublicMenuCategory[]
  item_count: number
}
export interface MenuEdition {
  id: ID
  version: number
  is_current: boolean
  effective_on: string
  published_by: string
  published_at: string
  branch_slug: string
  item_count: number
  payload: PublicMenu
}

/* ── POS modifiers (slice 3) ──────────────────────────────────────── */
export type ModifierSelection = 'single' | 'multi'
export type ModifierOptionKind = 'choice' | 'type' | 'addon' | 'instruction'
export type ModifierRole = 'forced' | 'optional'

export type ModifierDeltaDirection = 'add' | 'remove'
export type DeductionStatus = 'ready' | 'needs_data' | 'no_impact'

export interface ModifierOptionIngredient {
  id?: ID
  item_sku: string
  item_name_snapshot: string
  quantity: string
  unit: ID | null
  unit_code?: string | null
  direction: ModifierDeltaDirection
  sort_order: number
}
export interface ModifierOption {
  id?: ID
  name_en: string
  name_ar: string
  price_delta: string
  kind: ModifierOptionKind
  pos_mods_string: string
  variant_recipe: ID | null
  variant_recipe_name?: string | null
  no_consumption_impact: boolean
  deltas: ModifierOptionIngredient[]
  deduction_status?: DeductionStatus
  missing?: string[]
  /** deprecated inline add-on fields — still accepted, migrated to a delta */
  item_sku: string
  quantity: string | null
  unit: ID | null
  unit_code?: string | null
  is_available: boolean
  sort_order: number
}
export interface ModifierGroup {
  id: ID
  name_en: string
  name_ar: string
  selection: ModifierSelection
  min_select: number
  max_select: number | null
  notes: string
  option_count: number
  dish_count: number
  needs_data_count: number
  options: ModifierOption[]
  created_at: string
  updated_at: string
}
export interface ModifierReadinessRow {
  option_id: ID
  group_id: ID
  group: string
  name_en: string
  name_ar: string
  kind: ModifierOptionKind
  price_delta: string
  status: DeductionStatus
  missing: string[]
  has_match_key: boolean
  pos_mods_string: string
  delta_count: number
  variant_recipe: ID | null
  variant_recipe_name: string | null
  variant_recipe_published: boolean
  used_by: Array<{ dish_id: ID; dish: string; branch: string | null; pos_item_name: string; role: ModifierRole }>
  unused: boolean
}
export interface ModifierReadiness {
  summary: {
    ready: number
    needs_data: number
    no_impact: number
    total: number
    needs_match_key: number
  }
  options: ModifierReadinessRow[]
}
/** GET /cookbook/deduction-issues/ — inventory-platform's POS import issues,
 *  one per root cause, resolved to where each is fixed (deduction_issues.py). */
export type DeductionSide = 'cookbook' | 'inventory' | 'expected'
export interface DeductionIssue {
  code: string
  level: 'error' | 'warning'
  side: DeductionSide
  status: string
  brand: string
  item: string | null
  pos_item_name: string
  pos_modifier: string
  from_unit: string | null
  to_unit: string | null
  message: string
  fix: string
  inventory_fix: string
  retryable: boolean
  target: { type: string; id: string | null; label: string; path: string } | null
  branches: string[]
  lines: string[]
  imports: Array<{ id: string; date: string; branch: string }>
  occurrences: number
  qty_sold: number
  first_date: string
  last_date: string
}
export interface DeductionIssues {
  days: number
  since: string
  checked_at: string
  imports_scanned: number
  imports_with_issues: number
  summary: Record<DeductionSide, number>
  issues: DeductionIssue[]
}
export interface DishModifierRow {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  branch_ref: ID | null
  category: ID | null
  category_name: string | null
  pos_item_name: string
  group_count: number
  forced_count: number
  needs_data_count: number
}
export interface DishModifierGroupLink {
  id: ID
  group: ID
  group_name: string
  group_name_ar: string
  selection: ModifierSelection
  option_count: number
  needs_data_count: number
  default_role: ModifierRole
  sort_order: number
}
export interface DishModifierDetail {
  id: ID
  name_en: string
  name_ar: string
  recipe_code: string
  pos_item_name: string
  version: number
  modifier_groups: DishModifierGroupLink[]
  updated_at: string
}

/* ── dashboard ─────────────────────────────────────────────────────── */
/** One row of GET /cookbook/branch-food-cost/ — weighted: total cost / total price. */
export interface BranchFoodCost {
  branch_id: ID
  name_en: string
  name_ar: string
  /** dishes a customer can order — a dish sold with a choice of meat is one */
  dishes: number
  /** modifier / add-on recipes left out of the % */
  modifiers: number
  /** recipes averaged into their dish because they are its choices */
  choices: number
  priced: number
  unpriced: number
  uncosted: number
  total_cost: string
  total_price: string
  food_cost_pct: string | null
}

export interface BranchFoodCostPayload {
  target_pct: string
  branches: BranchFoodCost[]
}

export interface Dashboard {
  target_pct: string
  totals: {
    dishes: number
    production_recipes: number
    menus: number
    standards: number
    branches: number
  }
  food_cost: { avg_pct: string | null; over_target: number; priced: number }
  attention: {
    count: number
    items: {
      id: ID
      name_en: string
      name_ar: string
      recipe_code: string
      branch: string
      reasons: string[]
    }[]
  }
  over_target: {
    id: ID
    name_en: string
    name_ar: string
    branch: string
    food_cost_pct: string
    cost: string
    selling_price: string | null
  }[]
  branch_health: {
    branch_id: ID
    name_en: string
    name_ar: string
    menu_id: ID | null
    dishes: number
    avg_food_cost_pct: string | null
    over_target: number
    last_snapshot_at: string | null
    trend: { label: string; date: string; avg_food_cost_pct: string | null }[]
  }[]
  recent_activity: {
    id: ID
    kind: 'dish' | 'production'
    action: string
    action_display: string
    description: string
    recipe_id: ID
    recipe_name: string
    changed_by: string | null
    created_at: string
  }[]
  cost_trend: {
    label: string
    date: string
    avg_food_cost_pct: string | null
    total_cost: string
  }[]
}

/* ── inventory (proxied from inventory-platform) ────────────────────── */
export interface InventoryItem {
  id: ID
  sku: string
  name_en: string
  name_ar?: string
  unit_code?: string
  unit_name?: string
  unit_cost?: string
  category?: string
  category_display?: string
  item_type?: string
  item_type_display?: string
  barcode?: string | null
  image_url?: string | null
  is_active?: boolean
}

/** A production Store on inventory-platform — what PrepKitchen.inventory_store_id
 * points at (inventory-platform models prep kitchens as Stores with
 * store_type='production', not a separate entity). */
export interface InventoryProductionStore {
  id: ID
  name_en: string
  name_ar?: string
  is_active?: boolean
}

export interface InventoryItemDetail extends InventoryItem {
  unit_detail?: { code: string; name_en: string; name_ar?: string; category_display?: string }
  selling_price?: string | null
  reorder_level?: string | null
  shelf_life_value?: number | null
  shelf_life_unit?: string | null
  expiry_tracking?: boolean
  expiry_alert_days?: number | null
  origin_country?: string | null
  default_location_name?: string | null
  suppliers_info?: { id: ID; name_en: string; name_ar?: string; country?: string }[]
  notes?: string | null
}
