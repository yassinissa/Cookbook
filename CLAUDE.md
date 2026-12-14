# Cookbook — Engineering & Design Standards

Cookbook is a recipe-authoring system (Django REST + React/Vite/Tailwind)
for a restaurant group, integrating with a separate `inventory-platform`
service for item/store/branch data. See `README.md` for the architecture
summary and integration boundary.

## Role

When working in this repo, act as a senior software architect, senior
Django engineer, senior React engineer, senior UI/UX designer, and QA
engineer simultaneously. That means: get the data model and API contract
right, get the interaction and visual design right, and verify both work
before calling anything done — not just "the happy path returns 200."

## Current state (keep this section updated as the project evolves)

- **Backend**: `backend/apps/cookbook/` — models split into
  `models/{reference,recipes,standards,plating,item_supplement,history,menu}.py`,
  mirrored `serializers/`, `views.py` + `views_menu.py` + `views_standards.py`
  + `views_plating.py` + `views_specials.py` + `views_activity.py` + `views_dashboard.py`,
  `services.py`/`costing.py`/`nutrition.py`/`versioning.py`/`publishing.py`/`specials.py`/`menu_editions.py`.
  `apps/integrations/inventory_client.py` is the *only* place that talks
  to inventory-platform. Items/units/stores/branches are read live (never
  duplicated) — `get_items()` walks every page and returns *active* items
  only (for the ingredient picker); `search_items()` /
  `GET /api/inventory/items/search/` is one paged, server-searched page (for
  the Inventory screen). Ingredients reference inventory items by SKU
  string, not a local FK. Recipe versions share a `lineage_key` UUID (on
  `RecipeCardFields`); `dish-recipes/<id>/versions/` + `/diff/` and
  `cookbook/dashboard/` are the read-only aggregates on top.
  `DishRecipe.image` is an `ImageField` (Pillow) — the write serializer
  takes a base64 `image_data` (`''` clears it, ≤5 MB), mirrors the file URL
  into `image_url`, and the read serializers return `image_url` absolute.
  `MEDIA_URL=/media/` is served by an explicit `^media/` → `django.views.static.serve`
  route in `config/urls.py` in every environment (prod photos sit on a Render
  Disk mounted at `backend/media`); `DATA_UPLOAD_MAX_MEMORY_SIZE` is raised for
  the inline payload.
  - **Standalone read/action APIs**: `cookbook/dish-standards/`
    (`views_standards.py`) — addressed by *dish id*, list is one row per
    current dish (so QA sees gaps), `PATCH` upserts the `DishStandard`
    OneToOne *without* versioning the recipe or re-costing,
    `POST .../approve/` stamps `qa_approved_by` + `approval_date`.
    `cookbook/plating-guides/` (`views_plating.py`) — same dish-id-addressed
    shape as dish-standards: list is one row per current dish, `PATCH` upserts
    the `PlatingGuide` OneToOne (plate spec / garnish / build notes /
    `pickup_window_seconds` + common errors, all EN/AR) *without* versioning
    the recipe. Photos are nested in the write payload and reconciled by id —
    an entry with `id` is kept (caption / `pins` updated), one with
    `image_data` (base64) is added, any existing image absent from the list is
    dropped; unchanged photos never re-upload. `PlatingImage.pins` is a
    `[{n,x,y,label_en,label_ar}]` JSON list, x/y as 0–1 fractions. Gated
    `standard.view` / `standard.edit`; writes log `ActivityActionType.PLATING_UPDATED`.
    `cookbook/activity/` (`views_activity.py`) — merged, paginated,
    filterable audit feed over both `*ActivityLog` tables (dish
    branch-scoped, production prep-kitchen-scoped + `production.view`-gated;
    the dashboard's `recent_activity` is a small unfiltered slice of the
    same data).
  - **System-wide action log** (2026-10-15): everything that isn't a live
    recipe edit goes to `SystemActivityLog` (models/history.py, migration
    `0030`) — item conversions / nutrition / storage / allergens, menus +
    menu lines + build / snapshot / edition publish, specials, modifier
    groups + dish modifiers, branches, prep kitchens, users (password only as
    "set"/"changed", never the value) + activate/deactivate, roles, digest
    setting (incl. the email unsubscribe link), **recipe deletes** (the
    recipe's own log cascades away), **sign-ins** — success, wrong
    password, rate-limit block, and sign-out (the app's Sign out POSTs
    `/api/auth/logout/` before dropping its tokens; JWTs are otherwise
    invisible to the server); IP + user agent, never the password — via
    Django's `user_logged_in` / `user_login_failed` signals (`signals.py`;
    core's login view only *sends* them, so core never imports cookbook), and
    **every `manage.py` command run** (all commands subclass
    `audit.AuditedCommand`: args, ok/failed, output tail — new commands must
    too). Django-admin edits (reference data) come from Django's own
    `LogEntry`, merged into the feed rather than duplicated (migrations `0031`, `0032`).
    Written by `audit.py`: `AuditedViewSetMixin` (before/after snapshot
    around perform_create/update/destroy; a no-op save writes nothing;
    child rows flattened one field each, e.g. `conversion.line 1 Tbs`) or
    `record()` for custom actions. **Any new write endpoint must use one of
    them.** The subject is denormalised so rows outlive what they describe;
    `branch_ref`/`prep_kitchen_ref` are only for scoping. The feed
    (`views_activity.collect_activity`) merges all three logs; `kind` =
    `ActivityArea` (dish/production/item/menu/pos/admin/auth/system), each gated
    (item→`inventory.view`, menu→`menu.view`+branch, pos→`pos.manage`, auth→`admin.users`, system→any `admin.*`,
    admin→any `admin.*`), money fields stripped without `costing.view`.
    `GET cookbook/activity/export/?file=xlsx|csv` + the same filters →
    every matching row (cap 50k), .xlsx with an "Activity" sheet and a
    "Field changes" sheet (`file`, not `format` — DRF reserves that).
    `test_system_activity_log.py` pins it.
  - **Recipe change history vs. versions** (2026-10-12): two distinct things.
    A **version** is created when (owner's rule, 2026-10-12) the category,
    selling price, item name / description (`name_en`, `name_ar`,
    `taste_profile`), or the ingredients + quantities change — plus method
    steps and yield (`versioning._VERSIONED_FIELDS` + the line compare in
    `edit_is_a_new_version`; a pure ingredient re-order is not a version).
    Each new version gets a system-assigned **version code**
    (`versioning.version_code` → `Rev.01`, `Rev.02` …) stored in `revision`
    with `revision_date` = today; the write serializers ignore any
    client-sent `revision`, and the editors show it read-only. Everything else
    (station, prep time, waste %, notes, approvals, photo, allergens, a cost
    recalculation) is an **adjustment**: no version bump, but logged with the
    same detail. Every save writes an itemised before → after record onto the
    existing `*ActivityLog` row — `changes` (JSON from
    `versioning.diff_states(recipe_state(before), recipe_state(after))`:
    `fields` from/to, `ingredients` added/removed/changed/reordered, `steps`
    added/removed/changed, `allergens`), `version`, `is_new_version`
    (migration `0029`, which also backfills `version` from the old
    "Revised to vN" descriptions). A save that changes nothing writes no row.
    QA-standard and plating edits record `standard.<field>` / `plating.<field>`
    rows via `side_record_changes`. `GET cookbook/recipe-changes/`
    (`views_changes.py`, `recipe.history`, same scoping as the activity feed via
    `views_activity.scoped_log_querysets`, money fields stripped without
    `costing.view`) filters by `q` (name EN/AR or recipe code) / `type`
    (`version`|`adjustment`) / `kind` / `actor` / `date_from` / `date_to` /
    `recipe`; `all=1` adds publish / QA / plating events for a single recipe's
    timeline. Version rows that predate the log are rebuilt on read from the
    archived snapshots (`changes_reconstructed`). `versions/` now also returns
    `changed_by` / `changed_at`. `test_recipe_changes_api.py` pins all of it. a `recipe.publish`-gated
    `POST /cookbook/{dish,production}-recipes/<id>/publish/` action pushes a
    recipe to inventory-platform. Resolves SKU→item id and unit code→unit id
    against a live catalogue pull; unknown SKUs become `warnings`, not
    failures. First publish POSTs then re-finds the row by name (the
    platform's write response has no `id`) and stores it on
    `RecipeCardFields.inventory_recipe_id`; later publishes PATCH that id.
    `published_at` older than `updated_at` ⇒ `publish_stale`. Manual,
    per-recipe (button on the detail page). Verified end-to-end 2026-08-28.
    Setup: `INVENTORY_API_EMAIL` must be SUPER_ADMIN on inventory-platform
    (the local dev account `cookbook-service@greenhills.local` already is;
    a Render deploy needs the same), and each `PrepKitchen.inventory_store_id`
    must map to a production store there for production publishes.
    **Brand scoping** (2026-09-13): every publish sends `brand` = the dish's
    `Branch.slug` — inventory-platform keys `DishRecipe`/`POSItemMapping`
    identity by `(brand, name)`, so two branches can each publish a
    same-named dish at their own price without colliding. A dish with no
    `branch_ref` refuses to publish rather than risk a cross-brand collision.
    `manage.py publish_branch_dishes <slug> [--commit]` bulk-publishes every
    unpublished dish for one branch through the same `publish_dish_recipe`
    path (one shared `InventoryClient` for the batch, to stay under
    inventory-platform's login rate limit) — dry-run by default.
  - **Unit conversions to the stock unit** (`stock_units.py`, 2026-09-27):
    inventory-platform deducts stock (POS, voids, production batches) in each
    item's STOCK unit. `ItemUnits` works out "1 <recipe unit> = x stock
    units" per SKU: one stock unit is anchored by its measure size (KG, LTR)
    or by `ItemConversion` "1 <order_unit> = <pack_qty> <base_unit>" when
    order_unit IS the inventory stock unit (PKT, PCS, BOX); the item's own
    lines ("1 Tbs = 50 ml") beat generic unit sizes (`CostContext.own_amounts`
    — costing uses the same). Publish first checks every ingredient/delta line
    converts (else `RecipePublishError` listing them — nothing is pushed),
    then POSTs the per-item tables to `/items/recipe-conversions/sync/`
    (inventory `ItemUnitConversion`, replaced per SKU), then the recipe. A
    recipe "Pc" of a multi-piece PCS pack is re-sent in g. Conversion edits
    sync on save (`inventory_sync` in the response); bulk:
    `manage.py sync_recipe_conversions [--commit]`. Purchasing / ordering
    units are inventory-only (its pack sizes), never modelled here.
  - **Pack-priced inventory items** (2026-10-16): inventory prices ~770 items
    per packet/box/bottle/bag/tin/tray/bunch. `CostContext.price_for` now
    turns that into a per-base-unit price via the SKU's own
    `ItemConversion` "1 <order_unit> = <pack_qty> <base_unit>" (same anchor
    as `stock_units`, matched with `same_unit`); before, every such line
    costed as "no price". Without a pack size the issue text says what to add.
    **PCS counts as a pack too** (2026-10-18): inventory's PCS is often a
    bottle / pack, so the order is the same as `stock_units`' anchor —
    measure (kg, l) as itself, then the SKU's pack size ("1 PCS = 1500 ml"),
    and only without one is a PCS one piece. Before, PCS was always "one
    piece": production charged 3 bay leaves a whole pack (3.750 KWD) and left
    oil-per-bottle lines uncosted. `manage.py audit_piece_prices` lists what's
    still suspicious (piece-counted lines over 0.200 KWD/PCS, PCS items with
    no pack size).
  - **Prices come from inventory-platform** (2026-10-18): `price_for` uses
    inventory's `unit_cost` first — the weighted average its receiving
    approval re-computes (`receiving/views.py` there) — so purchasing →
    receiving → recipe cost needs nothing entered in Cookbook (there is no
    price screen here). Inventory keeps `unit_cost` (item, stock WAC, supplier
    prices) to **6 decimals** since 2026-10-22 (was 3, which shifted recipe
    totals); Cookbook uses the value unrounded and shows it via `format.unitCost`. The imported sheet cost on `ItemConversion`
    (`order_cost`/`cost_per_base_unit`) is only a fallback for an item
    inventory has no price for yet; the live preview labels it so.
  - **Stored cost is a snapshot**, refreshed on save, the Recalculate button,
    or `manage.py recalculate_costs [--kind dish|production] [--commit]`
    (dry-run default; saves only changed recipes + history row + "Cost
    recalculated" log as `system`; aborts if inventory-platform is
    unreachable). The `cookbook-recalc-costs` Render cron runs it hourly
    (`:15`) with `--quiet-if-unchanged` (no system-log row for a no-op run —
    `AuditedCommand.audit_skip`; failures always log). Re-costing must be
    idempotent for that: `serialize_cost_result` writes one spelling per line
    quantity (`_canon`; migration `0035` rewrote stored ones), else every
    editor save would look "changed" to the next cron run.
  - **Labour per brand** (2026-11-30): `Branch.labor_cost_enabled` (Brands screen,
    migration `0038`) off = no labour in any recipe cost of that brand; each recipe's
    `include_labor_cost` is kept. Off for Luma and Sando for now. Re-costing
    (cron + button) never touches `updated_at`, so it can't make a published
    recipe read "edited since last publish".
  - **Unit-guide import** (2026-10-16): the "cookbook guide unit .xlsx"
    workbook (gitignored) is one `Sheet1` with conversions + nutrition —
    `import_store_items --sheet Sheet1 --skip-cost` and `import_item_nutrition
    --sheet Sheet1`. Both now merge by default (hand-entered values/lines
    kept, `--replace` to overwrite), read the sheets' 1,000,000 placeholder
    as "not set", skip all-zero nutrition rows, and write in bulk (a
    per-row version against Render's Postgres took hours). Imported to Render
    2026-10-16 without costs: 2,136 conversions / 10,082 lines / 1,076
    nutrition rows.
  - **Live cost preview** (2026-10-18): `POST cookbook/cost-preview/`
    (`views_costing.py`, `costing.view`) costs *unsaved* ingredient rows with
    the same `cost_line` maths, writes nothing, and explains each line
    (`costing.explain_line`: price per base unit + source, the conversion
    used — item's own vs standard size — and the stock-unit deduction or the
    reason publish would refuse it). Item list cached 120s for it only.
    `IngredientEditor` calls it debounced (`useCostPreview`) — live per-row
    chip, click for the working, running total (ingredients + waste; labour
    is added on save). `test_cost_preview_api.py`, `IngredientEditor.test.tsx`.
  - **Branch food cost** (2026-10-20): `GET cookbook/branch-food-cost/`
    (`views_dashboard.BranchFoodCostView`, `costing.view`, branch-scoped) — per
    branch, sum(cost) / sum(selling price) over current dishes with both (weighted,
    not a mean of per-dish %); unpriced / zero-cost dishes are counted, not summed.
    Since 2026-11-30 (`_sellable_groups`): recipes in a `MenuCategory.is_modifier`
    category (Django admin flag, migration `0037`) are left out, and the `type`
    choices of one dish count as one dish at their average. Menu averages, the
    dashboard KPI and the digest still look at every recipe.
    That grouping lives in `sellable.py`, shared with the menu's **Build from branch
    dishes** (`menu_dishes`, 2026-12-14): no modifier portions, and a dish sold by
    choice goes on as its priced choices, not its unpriced base.
    Rendered as `BranchFoodCostStrip` above the Dish Recipes list (a tile doubles as
    the branch filter). `test_branch_food_cost_api.py`.
  - **Gotcha**: point `INVENTORY_API_BASE_URL` at `127.0.0.1`, never
    `localhost` — on Windows the `::1` attempt stalls for seconds before the
    IPv4 fallback, turning a 0.3s proxy call into 4-13s.
  - **Gotcha**: `InventoryClient` retries a connection failure once, but
    (fixed 2026-09-13) both attempts are now wrapped — every caller only
    ever catches `InventoryAPIError`, so a fully-down inventory-platform
    used to leak a raw `requests.exceptions.ConnectionError`/`Timeout` and
    500 the *whole* request. Since `apply_cost()` runs on every dish/
    production save, that turned an inventory-platform outage into a
    broken photo upload / broken save unrelated to costing. Now it degrades
    the same way a bad SKU does — cost shows $0 with a "not costed"
    warning instead of failing the save.
- **Frontend**: rebuilt 2026-08-26 as a routed TypeScript app (React 19 +
  Vite + Tailwind 3.4 + react-router 7 + @tanstack/react-query). Structure:
  `src/{components}` (design-system primitives), `src/shell` (AppShell /
  Sidebar / BottomNav / TopBar; `nav.ts` is the single nav source — full
  `NAV` for the desktop Sidebar, `BOTTOM_NAV` for the mobile bar whose
  last tab, "More", opens `src/features/more` = the whole capability-
  filtered nav as a screen), `src/features/{dashboard,dishes,menus,auth,
  more,placeholder,production,standards,activity,pos,inventory,labels,
  documents,settings,admin,kitchen}`, `src/lib/{api,queries,http,format,seed}`,
  `src/i18n` (bespoke EN/AR provider, full RTL via `dir` + logical
  `ms-*/pe-*` utils), `src/theme` (light/dark via `data-theme`), `src/pwa`
  (`UpdatePrompt` reload pill + `OfflineBanner`). **PWA/offline**: `vite.config.ts`
  `workbox.runtimeCaching` — `NetworkFirst` on `GET /api/*` (`cookbook-api`
  cache, 4s timeout, 7-day) so an offline iPad reads the last-loaded
  recipes/standards/plating; `StaleWhileRevalidate` on `/media/*`;
  `navigateFallback` to the precached shell. `queryClient` uses
  `networkMode:'offlineFirst'` so queries still fire offline (SW answers);
  writes fail fast and `parseApiError` returns the offline message. Slice 1
  screens built:
  - **Dashboard**; **Dish** list (thumbnails via `<DishImage>`, its
    placeholder covers photo-less dishes) / editor / detail (live cost
    breakdown, nutrition, version-history drawer + diff). The editor's photo
    field is a file upload (`<ImagePicker>`) — reads the file to a base64
    `image_data` on the recipe JSON; the backend `DishRecipe.image`
    `ImageField` stores it and mirrors the URL into `image_url` (served from
    `/media/`). Swapping a photo doesn't version the recipe.
  - **Production** (prep-kitchen) list / editor / detail — same shape as
    Dishes minus the plated photo, food-cost only (no labour — see below),
    yield card shows cost per output unit. `VersionDrawer` is shared
    (`kind="production"`).
  - **QA Standards** (`src/features/standards`) list / detail / editor —
    coverage KPIs + gap list + status filters; detail renders `StandardCard`
    (`StandardView.tsx`, extracted from DishDetailPage's old local one and
    reused there); editor reuses `QaStandardFields`; inline approve dialog.
    "Print scoresheet" renders a print-only `<ScoreSheet>` (expected value +
    a blank to fill) for a QA assessor to score a dish as served against the
    standard. Print CSS + shell `no-print` live in `styles/base.css`.
  - **Plating guide** — a `<PlatingPanel>` card on `DishDetailPage` (photo(s)
    with numbered callout pins via `<PinnedImage>` + numbered legend, plate
    spec, garnish, formatted pickup window, common errors) and a full editor
    at `/recipes/dishes/:id/plating` (`PlatingEditorPage.tsx`) — click a photo
    to drop a pin, drag / arrow-nudge to move it, bilingual pin + caption
    fields, photo reorder / delete. Gated `standard.edit`. Verified end-to-end
    2026-08-31.
  - **Activity & History** (`src/features/activity`) — every area of the
    system (Type select), rows expand to the before → after via the shared
    `ChangeDetail`, **Export sheet** / CSV buttons download the filtered set
    (`downloadActivityExport` — blob fetch so the JWT rides along). One URL-param-driven
    filterable feed (kind / action / actor / date / recipe / search) grouped
    by day. `feedParts.tsx` holds what it shares with Recipe Changes
    (`groupByDay`, `FilterField`, `FeedPager`, `FeedSkeleton`, and
    `useSearchParamInput` — a debounced URL-bound search box; writing each
    keystroke straight to the search params dropped characters).
  - **Recipe Changes** (`src/features/changes`, `/recipe-changes`, nav item
    gated `recipe.history`) — the audit feed for recipe edits: search by
    recipe name / code, All / New versions / Adjustments, by person, date
    range. `ChangeEntry` (badge, who, when, one-line summary, disclosure) +
    `ChangeDetail` (the itemised ingredients / method / allergens / details
    ledger) are shared with the per-recipe drawer. `VersionDrawer` (the
    "Recipe history" button on dish + production pages) now has two tabs:
    **Change history** (that recipe's full timeline incl. publish / QA /
    plating) and **Versions** (who made each, compare to current — rendered
    with the same `ChangeDetail`).
  - **Menus** list / branch detail (trend charts, snapshots). The branch
    detail has a **Menu / Specials calendar** tab switch. The calendar
    (`src/features/menus/SpecialsCalendar.tsx` + `PeriodEditor.tsx`) is
    Slice 2 feature 4a: `MenuPeriod` / `MenuPeriodLine` (models/menu.py) are
    dated windows carrying *operations* (`add`/`remove`/`reprice`/
    `replace_photo`/`replace_copy`) over the base menu — never a copy.
    `apps.cookbook.specials.resolve_menu(menu, on)` applies every period
    active on a date, low→high precedence (`event` > `daily_special` >
    `seasonal`, then latest start), and is the one real piece of logic.
    `MenuLine` gained `menu_description_en/_ar` (customer menu copy — not
    `taste_profile`, not `pos_name`). API: `cookbook/menu-periods/` CRUD
    (`views_specials.py`, branch-scoped, `menu.view`/`menu.edit`, nested
    lines reconciled by id) + `cookbook/menus/<id>/effective/?on=YYYY-MM-DD`
    (`MenuViewSet` action → `resolve_menu`). No recipe version bump, no
    costing. `test_specials_api.py` pins op application, precedence, weekday
    mask, date boundaries, the draft flag, the nested-line write + scope.
    **Feature 4b (`EditionsPanel.tsx` on the same tab):** `menu_editions.py`
    `publish_edition(menu, on)` resolves the effective menu, strips every cost
    field, adds allergens + calories, freezes it into an immutable
    `MenuEdition` (`is_current`/`version` like recipes). `Branch.slug`
    (auto-filled from `name_en`) + a new `menu.publish` capability
    (Administrator + Executive Chef; accounts migration `0004`). API:
    `POST cookbook/menus/<id>/publish-edition/` (`menu.publish`) +
    `GET .../editions/`. The public surface is
    `GET /api/cookbook/public-menu/<slug>/` and `.../qr/` — both
    `authentication_classes=[]` + `AllowAny` + `PublicMenuThrottle`
    (`public_menu` scope, LocMem `CACHES`, cache busted on publish). The
    payload is a hand-written whitelist — never a `ModelSerializer` — and
    `test_menu_editions_api.py` asserts no cost/margin/supplier key survives
    (recursive walk). Frontend: `src/features/menus/PublicMenuPage.tsx` at
    `/m/:slug` — outside `RequireAuth`, `React.lazy`, its own bare shell,
    EN⇄AR toggle, route-scoped `@media print`. Verified end-to-end 2026-09-02.
    Not in v1: server-rendered PDF, scheduled auto-publish.
  - **POS modifiers** (Slice 3 — scope artifact `189ad7f1`).
    `models/modifiers.py`: `ModifierGroup` (selection single/multi +
    min/max_select) → `ModifierOption` (`price_delta`, `kind` =
    choice/type/addon/instruction, `pos_mods_string` [the Lavu sales-report
    match key], `variant_recipe` FK for `type`, `item_sku`+qty+unit for
    `addon`). `DishModifierGroup` hangs a group off a base `DishRecipe`
    (global — this is what publishes); `MenuLineModifier` is per-branch menu
    display only. **3a** `manage.py import_pos_menu "<xlsm>" [--branch Dine]
    [--dry-run]` parses the "040 Dine (Menu POS Applications)" workbook's
    three POSLavu sheets — cleans EN/AR slash names + tatweel, drops marker
    rows, guesses `kind` from the sheet + price (`_VARIANT_PRICE` = 2.0 KWD),
    infers selection/limits, attaches groups to dishes by `pos_item_name`
    then `name_en`, reports unmatched. Idempotent. `test_pos_import.py`.
    **3b** `views_modifiers.py` — `cookbook/modifier-groups/` CRUD (nested
    options reconciled by id, `pos.manage`) + `cookbook/dish-modifiers/`
    (dish-id-addressed, branch-scoped, PATCH replaces the `DishModifierGroup`
    set, no recipe version bump). Frontend `src/features/pos/` — the `/pos`
    route (was ComingSoon) is `ModifiersPage` (Groups / By-dish tabs) +
    `ModifierGroupEditor` drawer + `DishModifierDrawer`; `DishModifierPanel`
    on the dish detail rail. `test_modifier_api.py`. **3c**
    `publishing.py::_publish_pos_modifiers` — `publish_dish_recipe` also pushes
    a `POSItemMapping` for the base dish + each `type` option (→ its
    `variant_recipe.inventory_recipe_id`) and a `POSAddonIngredient` for each
    `addon` option, via `inventory_client.upsert_pos_mapping` /
    `upsert_pos_addon` (find-by-key then POST/PATCH). Missing `pos_mods_string`,
    an unpublished variant, or an unknown add-on SKU each become a `warning`,
    never a hard failure; `PublishControl` renders the warning list.
    `test_pos_publish.py` (fake client). **3d** `menu_editions._modifier_blocks`
    adds a per-item `modifiers` block to the public payload (Slice 2 4b) — group
    name + role + selection + each *available* option's name and `price_delta`,
    nothing else (`test_menu_editions_api.py`'s recursive no-leak walk covers
    `kind`/`item_sku`/`pos_mods_string`). `PublicMenuPage` renders it as a
    "Choose one" / "Add" line; that page now keys its own UI strings off the
    customer's EN/AR toggle (a local `STR` map) instead of the app `t()`.
    **Pick rules are not edited here** (owner, 2026-10-28): a group's
    selection / min / max are never published — Lavu enforces its own, nobody
    here can change the POS, and the owner doesn't use the QR menu — so the
    group editor no longer shows them (an existing group keeps its stored
    values; a new one is saved as "any number"). The modifier screens show only
    what affects deduction. Readiness has a "No POS text" filter.
    **Sales deduction tab** (`/pos?tab=deduction`, `DeductionTab.tsx`):
    `deduction_issues.py` reads inventory-platform's POS sales imports
    (`InventoryClient.get_pos_reports` / `get_pos_report` / `get_branches` —
    read-only; only `partial`/`failed` imports are opened) and groups every
    `POSImportLine.issues` entry by root cause, then resolves it against
    Cookbook data: `side` = `cookbook` (with a `target` link — dish, item
    conversions via `/inventory?q=<sku>`, group editor via `/pos?group=<id>`,
    dish modifiers via `/pos?tab=dishes&dish=<id>`) / `inventory` (short
    stock, branch brand) / `expected` (option marked "no stock impact").
    Dishes match inventory's way: brand = `Branch.slug`, normalised POS name
    then `name_en`; options by normalised `pos_mods_string` (incl. compound
    parts). `GET cookbook/deduction-issues/?days=` (`pos.manage`,
    brand-scoped, cached 120s, `refresh=1` bypasses, 502 when inventory is
    unreachable). Fixing in Cookbook doesn't touch past imports: unmatched /
    no-stock lines need inventory's Re-apply; a skipped modifier's past sales
    stay base-only. `test_deduction_issues.py`, `DeductionTab.test.tsx`.
    **Renaming a published dish** (2026-11-01): inventory keys delta rows on the
    exact text but matches a sale on the normalised text, so a row under an old
    POS spelling would deduct on top of the new one.
    `publishing._prune_superseded_deltas` drops those (and rows for a modifier
    text no option has any more) on every publish. `publish_branch_dishes` now
    only touches current versions (it used to pick up archived ones) and takes
    `--include-stale` / `--exclude NAME`. `manage.py fix_sando_pos_data` is the
    one-off that copied Lavu's spelling for Sando; each step checks the value
    it expects and skips rather than overwrites a row that has moved on.
    Two Lavu items can share an English name (Sando's two Mini Spinach): with no
    POSItemMapping inventory falls to an exact match on the full text, so
    each dish's POS name carries Lavu's whole string — attaching a modifier
    group to one would publish a mapping and merge them again.
    **inventory-platform already has the deduction pipeline**
    (`apps/pos_integration/`: `POSImport` upload → classify BASE/TYPE/ADDON/
    INSTRUCTION → `POSItemMapping` / `POSAddonIngredient` → deduct stock).
    Source workbooks are gitignored (`/*.xlsm`).
    **Loading a whole brand menu** (2026-11-29, built for Luma):
    `manage.py load_menu_bundle <bundle.json> [--commit] [--user X]` loads
    dishes (ingredients in the chef's units, steps, waste %, prep time, POS
    name), the brand's own category/section lists, modifier groups (`type`
    options → `variant_recipe`, `addon` options → deltas from the cook book's
    portion recipes, notes → `instruction` + no stock impact) and the
    dish↔group links — all through the API as a superuser, so validation,
    costing, versioning and audit logs are the screens'. Dry run = the whole
    load in a rolled-back transaction. Idempotent (no phantom versions —
    step numbers must be 1…N). A *shared* category is copied as
    "<name> (<Brand>)" instead of being taken from the brands without a list.
    The bundle is built off-repo from the cook book + "Menu POS Applications"
    workbooks (`/.luma-import/` scripts, `/*bundle*.json`, both gitignored —
    business data). `test_load_menu_bundle.py`.
  - **Inventory
    Items** (`src/features/inventory` — server-searched, paged table +
    detail drawer showing the full item definition: photo,
    type/category/status, SKU + barcode, origin, unit cost, selling price,
    reorder level, shelf life, expiry, location, suppliers; the inventory
    fields are read-only [reads through the Cookbook proxy — `/items/<id>/`
    returns the full `ItemSerializer`], but the drawer also carries four
    editable Cookbook-local supplement panels — `ItemSupplementPanels.tsx`,
    each a view/inline-form section hitting `/cookbook/item-{nutrition,
    conversions,storage}/<sku>/`: **Nutrition facts**, **Measurement conversions**
    (what one inventory stock unit holds — "1 PKT = 500 g", skipped for a
    measure stock unit — plus free per-item lines "1 Tbs = 50 ml / 50 g",
    and the piece counts; saving syncs to inventory-platform, see
    `stock_units.py` above. Imported sheet data keeps its tsp/cup ladder
    lines), **Storage & shelf life** (`ItemStorage` —
    band + hours-from-prep + after-opening life + handling text + a label
    line; inventory-platform's own shelf life is receipt-based, this is the
    prep-kitchen number), and **Allergens**).
  - **Prep labels** (`src/features/labels/LabelSheetPage.tsx`, `/labels/:itemId`)
    — reached from an item's Storage panel; picks count / prepped-by / batch /
    stock (label roll vs A4 3-up), computes use-by = now + `shelf_life_hours`
    in `Asia/Kuwait`, prints date labels via a route-scoped `@media print`
    block that swaps `@page` size per stock. Verified 2026-08-31.
  - `<PublishControl>` (`src/components/`) on the Dish + Production detail
    rail — publish/re-publish button + status (not published / published
    Xago / edited-since), gated `can('recipe.publish')`.
  - **Settings** (`src/features/settings/SettingsPage.tsx`, `/settings`,
    reached from the TopBar user menu, not `nav.ts`) — currently one card: the
    **weekly cost-report digest** opt-out toggle (`useDigestSubscription` →
    `GET/PATCH /cookbook/digest-subscription/`). The digest itself is
    backend-only: `models/reporting.py` (`DigestSubscription` — opt-out,
    `weekly`/`off`, `unsubscribe_token`), `reporting.py`
    (`build_weekly_digest(user)` — over-target dishes, cost movers from
    `DishPriceHistory`, `cost_breakdown.issues` gaps, branch-scoped via
    `access_for`; returns `None` when empty so no "nothing to report" email;
    shares `TARGET_PCT` / `dish_food_cost_pct` with `views_dashboard.py`),
    `views_reporting.py` (the subscription view + a public, auth-less
    `.../public/digest/unsubscribe/<token>/`), `templates/cookbook/email/`
    (html + txt), and `manage.py send_cost_digest [--dry-run] [--user X]
    [--force]` — opt-out enrolment (every active `costing.view` user with an
    email), 5-day resend guard, empty-digest skip. Run weekly by the
    `cookbook-cost-digest` Render cron in `render.yaml` (`0 4 * * 1` UTC).
    Needs `EMAIL_*` + `FRONTEND_URL` settings; dev forces the console backend.
    Verified end-to-end 2026-09-02.
  - **Documents** (`src/features/documents/`) — `/documents` is a hub of four
    independent print-to-PDF tools, each its own sub-page (`/documents/{recipe-card,
    station-pack,prep-book,scoresheet}`), all gated `document.export`. No backend:
    every sheet is a presentational component fed by the existing detail hooks,
    wrapped in `<PrintFrame>` (a `no-print` toolbar + an injected route-scoped
    `@media print` block — same technique as `LabelSheetPage`), and `window.print()`
    is the export. `print/RecipeCardSheet` (dish|production — header, optional photo,
    ingredients, method, yield, allergens, optional cost block; `lang` = en/ar/both),
    `print/StandardSheet` (spec/sensory/taste tables, expected values only),
    `print/PlatingSheet` (reuses `<PinnedImage>`). The scoresheet tool reuses the
    existing `<ScoreSheet>` (force-shown on screen via a scoped style override).
    Shared `.doc-sheet` / `.doc-section` / `.doc-page-break` print rules live in
    `styles/base.css` next to `.print-sheet`. Verified end-to-end 2026-09-08.
  - **POS** route: see the POS modifiers entry above (shipped). The old
    `ComingSoonPage` placeholder is gone (no `ready: false` nav items remain).
  - **Kitchen** (`src/features/kitchen/`, `/kitchen`) — the staff floor
    screen: photo-forward, search-first, read-only (no cost, no price, no
    admin chrome; full CRUD stays on the regular Dish/Production screens).
    `KitchenPage` self-gates on `can('dish.view')`/`can('production.view')`
    rather than a route-level capability, so it shows whichever of the
    Dishes/Production tab(s) the caller can see (both → a tab switch) or an
    access-denied empty state if neither; grouped-by-category card grid that
    collapses to a flat relevance list once the big search box has a query.
    `KitchenDishPage`/`KitchenProductionPage` are the per-recipe guide —
    hero photo, allergens banner (never buried), ingredients, method,
    quick-glance facts, the QA standard (`StandardCard`, reused from
    `standards/StandardView.tsx`), and — for dishes — the plating guide
    (`<PlatingPanel canEdit={false}>`) as the finale. Redesigned same day
    (2026-09-13) from a first pass into this shape. Added alongside two new
    scoped roles (below) that exist specifically to read this screen and
    nothing else.

  **Labour cost is deferred** until a separate HR app exists — the
  Production editor hides labour fields and sends `include_labor_cost:
  false`; `Section` stays in the model but its labour role is dormant.
  `VITE_USE_SEED=1` serves `src/lib/seed` (curated Lebanese demo data)
  instead of the API — hermetic, for the leadership demo.
- **Design system** ("Test-Kitchen Ledger", 2026-08-26 pass): tokens are CSS
  custom properties in `src/styles/tokens.css` (`--surface`, `--ink`,
  `--accent`, `--accent-on` [text on an accent fill], status families,
  `--shadow-e1/e2/e3` [warm-tinted elevation], `--spice-1..4` + `--spice-rail`
  [the signature: a sumac→saffron→za'atar gradient]) with a real second palette
  under `:root[data-theme="dark"]` — precomputed hex/rgba only, no
  `color-mix()`, no `/alpha` on tokens, no `dvh`, no container queries (iOS 15
  Safari on the kitchen iPads). `tailwind.config.js` maps tokens to
  `bg-surface`/`shadow-e2`/`bg-spice-1`/etc. `src/styles/base.css` paints the
  atmosphere (a warm lit ground + grain on `body::before/::after`, `#root` is
  the stacking context above it) and holds `.stagger` (one orchestrated
  entrance per screen), `.card-lit`/`.card-lit-hi`, `.spice-rail(-h)`, `.lift`.
  `<CountUp>` animates figures; all motion respects `prefers-reduced-motion`.
  Fonts: Hanken Grotesk (UI), IBM Plex Mono (every number/`.tnum` — set
  `font-mono` on headline figures too), Fraunces (`font-display` — page titles,
  hero numbers, login). Reusable instruments: `<Stat>` (KPI gauge), `<Card
  elevated rail>`, `<Meter>`, `<Sparkline fluid>`. Primitives in
  `src/components/*` — reuse/extend before adding new. The old
  `RecipeFormFields.jsx` and flat `*.jsx` screens are deleted.
  **Gotcha**: Vite's StatReloader misses `.tsx`/`.py` changes on Windows —
  restart the dev server (and run Django with `--noreload`) rather than
  trusting HMR when a route or endpoint 404s after an edit.
- **List screens** (2026-12-14) — Dishes, Production, Standards, Kitchen share:
  `lib/useStickyParams` (filters in the URL, remembered per session: opening the
  list without a filter restores the last ones, clicking its nav link while on it
  clears them, sign-out forgets them), `components/ListToolbar` (`ListToolbar`,
  `SearchInput`, `FilterSelect`, `FilterButtons`, `ChipRow`),
  `lib/useProgressive` (rows added as you scroll — 619 dishes were 27k DOM
  nodes) and `lib/recipeFilters`. Use these for any new list. **Categories are
  only offered once a branch is picked** (or when the user sees just one).
  `AppShell`'s `ScrollRestoration` keeps these four lists at their scroll
  position; every other page opens at its top.
  **API lists**: `AppPagination` takes `?page_size=` (max 1000; default 25) and
  `fetchAllPages` asks for 1000. A list screen that filters in the browser must
  use `fetchAllPages`, never `listData` on a paged endpoint — Standards showed 25
  of 619 dishes that way. The recipe list query loads no lines / steps / logs
  (`RecipeViewSetBase.get_queryset`, `list_related`); it took ~18s when it did.
  `test_recipe_list_paging.py`, `DishListPage.test.tsx`.
- **Screens load on demand** (2026-12-14): `router.tsx` wraps every signed-in
  screen in `page(() => import(…), 'XPage')` — add new ones the same way, never a
  plain import. `AppShell` holds the `Suspense`; `main.tsx` reloads once when an
  old tab asks for a chunk a release removed.
- **Over-target sheet** (2026-12-14): `GET cookbook/over-target/export/?branch=`
  (`views_food_cost.py`, `costing.view`, branch-scoped) — .xlsx of dishes above
  `TARGET_PCT`, worst first, with the price / cost cut that reaches it and the top
  3 ingredients; "Download cost list" on Dish Recipes when Show = over 30%. Every
  Excel download goes through `exports.xlsx_response`.
- **Accessibility**: `--ink-subtle` is set to pass 4.5:1 on every surface in both
  themes — check the ratio before lightening it. A clickable table row needs a
  real link / button inside it (keyboard).
- **Per-brand category / section lists** (2026-10-15, migrations `0033`/`0034`):
  `MenuCategory.branches` + `Section.branches` (M2M). A brand with any assigned
  uses only its own list; a brand without one uses the unassigned items
  (`models.reference.brand_options` — mirrored by
  `features/dishes/brandOptions.ts` in the dish editor, which also clears a
  pick that isn't on a newly chosen brand's list). `DishRecipeWriteSerializer`
  enforces it only when the value is new or the brand moved, so older dishes
  stay editable. Sando's 16 categories + 23 sections are seeded by `0034`.
  Managed on the **Brands screen** (`BranchesPage` → `BrandListEditor.tsx`,
  Shared list / Own list + chip checklist + "add a new one"): the brand
  serializer takes `category_ids` / `section_ids`, and `reference/categories`
  + `reference/sections` accept create/update (`admin.branches`, audited) —
  new items are created already tied to that brand. Django admin still works.
  **`Drawer` gotcha (fixed 2026-10-15):** its open effect used to depend on
  `onClose`, so any parent re-render re-focused the first field and scrolled
  the panel to the top; `onClose` is now read through a ref.
  Production recipes (prep kitchens, no brand) still see every section.
- **Access control**: `backend/apps/accounts/` — capability catalogue
  (`capabilities.py`, code-owned; `manage.py sync_capabilities` mirrors it to
  `Capability` rows), `Role` (bundles capabilities + a default data scope),
  `UserProfile` (role + per-user scope override + `extra_`/`denied_capabilities`).
  `access.py::access_for(request)` is the one resolver (memoised on the
  request); `permissions.py` gives `capability_required(by_action=…)` and
  `ScopedQuerySetMixin`. Every cookbook viewset is capability-gated and
  scope-filtered (dishes/menus by branch → `branch_ref`, production by prep
  kitchen → `ProductionRecipe.prep_kitchen_ref` → new `cookbook.PrepKitchen`).
  Serializers strip cost/price fields when the caller lacks `costing.view`
  (`serializers/mixins.py::HidesCostingFields`). `recipe.publish` (added
  2026-08-28) gates the inventory-platform push; `menu.publish` (added
  2026-09-02) gates the public QR-menu publish; `admin.branches` (added
  2026-09-13) gates the Branches (brand) admin screen — Administrator +
  Executive Chef, each with an accounts migration (`0003`, `0004`, `0005`)
  that re-syncs role grants; `admin.prep_kitchens` (added 2026-09-17,
  migration `0008`, Administrator only — mirrors `admin.branches`) gates
  the equivalent Prep Kitchens admin screen. Add a capability then bump a
  migration like them. **2026-09-13**: a data-migration bug meant every edit-capable role
  (Restaurant Cook, Prep Cook, Branch Manager, Prep Kitchen Manager) had
  never been granted `costing.view` — saving a recipe as one of those roles
  silently wiped its price fields, since the write serializer round-trips
  through `HidesCostingFields`; migration `0007` fixes the grant. `/api/auth/me/`
  returns the resolved capabilities + scope; `/api/accounts/{roles,users,capabilities}/`
  is the admin API (gated on `admin.roles` / `admin.users`). Superuser
  bypasses everything. Frontend: `src/auth/AuthProvider` + `guards.tsx`
  (`RequireCapability`), nav + action buttons gated by `can(cap)`,
  `src/features/admin/` screens (`BranchesPage.tsx`, added 2026-09-13, is
  create/edit-only — no delete, since `Branch.slug` is the brand key every
  publish keys off and branches are referenced too widely to remove
  safely; `PrepKitchensPage.tsx`, added 2026-09-17 on the same pattern —
  until then `PrepKitchen` had no in-product create/edit path at all,
  despite `PrepKitchen.inventory_store_id` being a hard-required field for
  production-recipe publish, see `publishing.py`). Two dead fields were removed the same day as cleanup:
  `Branch.code` (unused, never seeded) and `DishRecipe.branch` (a legacy
  duplicate of `DishRecipe.branch_ref`, which is the only branch FK now).
  Seed builds carry a TopBar **identity switcher**
  (`src/shell/IdentitySwitcher.tsx`) to demo scoped users.
  - **Per-brand/per-kitchen floor roles** (2026-09-13, migration `0006`):
    four roles narrower than Restaurant/Prep Cook, added for the Kitchen
    screen — **Branch Staff** and **Prep Kitchen Staff** get just
    `dish.view`/`production.view` + `nutrition.view` (no edit, no pricing)
    scoped to their own branch/prep-kitchen; **Branch Manager** and **Prep
    Kitchen Manager** get full add/edit/delete on their own branch/prep-
    kitchen only — the admin experience narrowed to one location. All four
    ship with
    `grants_all_branches`/`grants_all_prep_kitchens: False`, so every user
    assigned one of these **must** get an explicit scope (`UsersPage` now
    requires and surfaces that — see below) or they can see nothing.
  - **`UsersPage` scope enforcement** (2026-09-13): a user on a
    narrowly-scoped role (`grants_all_branches`/`grants_all_prep_kitchens:
    False`, including the pre-existing Restaurant Cook/Prep Cook) now can't
    be saved without an explicit branch/prep-kitchen assignment — the admin
    UI surfaces the requirement instead of silently producing a user who
    can't see any data.
- **Testing**: `backend/apps/{cookbook,accounts,integrations}/tests*` — 200+
  test methods. The older cookbook suites use superuser clients (RBAC
  bypassed — `apps/accounts/tests/` covers enforcement broadly), but the
  newer ones (`test_{production,standards,plating,activity,publishing}_api.py`,
  `test_branches_api.py`, `test_kitchen_and_branch_roles.py`) exercise
  scoped non-superusers and capability gates directly. `apps/integrations/tests.py`
  (added 2026-09-13) pins `InventoryClient`'s retry-wrapping — both the
  first- and second-attempt connection failure on `_login`/`_request`/the
  401-relogin path surface as `InventoryAPIError`, never a raw
  `requests` exception. `test_item_conversion_api.py`
  / `test_item_storage_api.py` pin the per-SKU supplement write paths (and the
  conversion one's effect on costing).
  `test_plating_api.py` pins the dish-id upsert (no recipe version bump) and
  the id-keyed photo reconcile + pin normalisation. `test_cost_digest.py`
  covers `build_weekly_digest` (branch scoping, over-target sort, movers, the
  empty→`None` skip), the subscription endpoint + validation, the public
  unsubscribe (auth-less + idempotent), and `send_cost_digest` (opt-out
  enrolment, resend guard, dry-run). `test_publishing.py` fakes
  `InventoryClient` — nothing in the suite hits the network.
  **Frontend**: Vitest + Testing Library (`vitest.config.ts`, jsdom,
  `src/test/setup.ts`). `*.test.ts(x)` next to the unit under test — so far
  `lib/format`, `lib/parseApiError`, `lib/cn`, `components/States`. `npm run
  test` (CI runs it). Smoke-level for now; grow it alongside new screens.
  Grow both suites alongside new work.
- **Auth**: JWT via default Django `User` (+ `accounts.UserProfile`), one
  superuser (`cookadmin`). Refresh tokens are single-use and revocable
  (2026-10-15): simplejwt's `token_blacklist` app is installed, so
  `ROTATE_REFRESH_TOKENS` + `BLACKLIST_AFTER_ROTATION` really retire a
  spent token; Sign out POSTs its refresh token to `/api/auth/logout/` to
  kill it; a password change or deactivation (any path — admin API, Django
  admin, `changepassword`) revokes every session via the User save hooks in
  `apps/core/tokens.py`. An issued access token still lives out its 60 min.
  The frontend's refresh tolerates another tab having just rotated the pair. Roles: Administrator / Executive Chef / QA Manager
  / Cost Controller / Restaurant Cook / Prep Cook / **Branch Staff / Branch
  Manager / Prep Kitchen Staff / Prep Kitchen Manager** (the last four added
  2026-09-13 for the Kitchen screen — see the per-brand/per-kitchen floor
  roles note above), seeded and admin-editable.

## Non-negotiables

- **Never produce a generic AI-looking interface.** No default-looking
  dashboards, no purple-to-blue gradients, no every-card-has-a-shadow
  sameness. Build premium enterprise SaaS quality — see the `premium-ui`
  skill before touching any screen.
- **Inspect before modifying.** Read the existing model/serializer/
  component before changing it. Don't guess field names or props.
- **Follow existing architecture** (the SKU-reference pattern, the
  abstract-base-model split, the ViewSet/serializer shape) unless there's
  a concrete technical reason to deviate — and say what that reason is
  when you deviate.
- **Don't merge distinct concerns.** This codebase deliberately keeps
  things separate that look similar but aren't: `MenuCategory` (customer-
  facing menu section) vs `Section` (kitchen station, drives labor cost)
  vs item categories on inventory-platform; `StandardMeasurementConversion`
  (fixed global unit math) vs `ItemConversion` (per-ingredient, density-
  dependent). When adding a new field, ask whether it's really the same
  concept as something existing before reusing it.
- **Don't duplicate components.** Check `RecipeFormFields.jsx` and
  whatever shared components exist before writing a new input/table/modal.
  If two screens need the same pattern, extract it once both exist, not
  speculatively before the second one does.
- **Keep business logic server-side.** Cost calculation, versioning,
  validation rules live in Django (`services.py`, serializers, model
  methods). React owns presentation and local UI state only.
- **Backend validation is not optional.** Every write path needs
  serializer-level validation and a real error response shape the
  frontend can render — not a raw 500.

## UI/UX bar

Every screen needs, not just the happy path:
- Loading state (skeleton, not just a spinner, once real data density
  exists — spinners are fine for now given the DB is nearly empty, revisit
  once list views have real rows)
- Empty state (with a clear next action, not just "No data.")
- Error state (with what went wrong and what to do next)
- Success feedback for every mutation (toast/inline confirmation, not
  silent success)

Responsive by default — nothing new should only work at desktop width.
Accessible by default — real labels, keyboard navigation, focus states,
sufficient contrast. See the `premium-ui` skill for the concrete
tokens/patterns to use for all of this.

## Testing

There is no test suite yet. When you add a feature with real logic
(cost calculation, versioning, a validation rule), add a test for it —
`apps/cookbook/tests/` for backend (pytest or Django's own
`TestCase` — match whatever the first test file establishes), and don't
leave a growing pile of untested business logic. Don't retrofit tests
for existing code as a separate project unless asked; grow coverage
alongside new work.

## Before declaring anything done

1. Run the actual request/response cycle (backend) — via Django's
   `APIClient` in a shell, not just reading the code.
2. Click through the real UI in the browser (see the project's preview
   tooling) — create, edit, view, delete, and check the empty/error
   states, not just the happy path with pre-filled data.
3. If you touched a model, run `python manage.py check` and confirm the
   migration is generated and applied.
4. Clean up any test data you created during verification.

## What NOT to do

- Don't add a UI library (MUI, Ant, Chakra) without asking — the design
  direction is bespoke Tailwind, per the `premium-ui` skill.
- Don't introduce a global state library (Redux, Zustand) for what
  `@tanstack/react-query` (already installed, barely used) or local state
  can handle.
- Don't invent new inventory-platform integration paths — everything
  goes through `apps.integrations.inventory_client`.
