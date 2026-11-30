"""
Dashboard aggregate — one call for the landing screen.

Read-only, computed from models that already exist (dish/production recipes,
menus, snapshots, activity logs). No new tables. The frontend renders KPIs,
"needs attention", "over food-cost target", per-branch menu health and a
recent-activity feed from this single payload.
"""
from decimal import Decimal, InvalidOperation
from itertools import chain

from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.access import ALL, access_for
from apps.accounts.permissions import capability_required

from .models import (
    Branch, DishModifierGroup, DishRecipe, DishRecipeActivityLog, DishStandard, Menu, MenuSnapshot,
    ModifierOptionKind, ModifierRole, ProductionRecipe, ProductionRecipeActivityLog,
)
from .reporting import TARGET_PCT, dish_food_cost_pct as _dish_food_cost_pct


def _dec(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _attention_reasons(dish):
    reasons = []
    if dish.rating_status in ('attention', 'fix'):
        reasons.append(f'rating:{dish.rating_status}')
    if not dish.cost or Decimal(dish.cost) == 0:
        reasons.append('no_cost')
    if dish.selling_price is None:
        reasons.append('no_price')
    else:
        fcp = _dish_food_cost_pct(dish)
        if fcp is not None and fcp > TARGET_PCT:
            reasons.append('over_target')
    if (dish.cost_breakdown or {}).get('issues'):
        reasons.append('uncosted_lines')
    return reasons


class DashboardView(APIView):
    permission_classes = [capability_required(default='dashboard.view')]

    def get(self, request):
        access = access_for(request)
        branch_scope = access.scope.branch_ids   # set[str] | ALL
        show_cost = access.can('costing.view')

        dish_qs = DishRecipe.objects.filter(is_current=True).select_related('branch_ref', 'category')
        branch_qs = Branch.objects.all()
        menu_qs = Menu.objects.filter(is_active=True).select_related('branch')
        snap_qs = MenuSnapshot.objects.select_related('menu__branch')
        if not access.is_superuser and branch_scope is not ALL:
            ids = list(branch_scope)
            dish_qs = dish_qs.filter(branch_ref_id__in=ids) if ids else dish_qs.none()
            branch_qs = branch_qs.filter(id__in=ids) if ids else branch_qs.none()
            menu_qs = menu_qs.filter(branch_id__in=ids) if ids else menu_qs.none()
            snap_qs = snap_qs.filter(menu__branch_id__in=ids) if ids else snap_qs.none()

        dishes = list(dish_qs)

        fcps = [(d, _dish_food_cost_pct(d)) for d in dishes]
        rated = [f for _, f in fcps if f is not None]
        avg_pct = (sum(rated) / len(rated)).quantize(Decimal('0.01')) if rated else None
        over = [(d, f) for d, f in fcps if f is not None and f > TARGET_PCT]

        attention = []
        for d in dishes:
            reasons = _attention_reasons(d)
            if reasons:
                attention.append({
                    'id': str(d.id),
                    'name_en': d.name_en,
                    'name_ar': d.name_ar,
                    'recipe_code': d.recipe_code,
                    'branch': (d.branch_ref.name_en if d.branch_ref_id else ''),
                    'reasons': reasons,
                })

        over_sorted = sorted(over, key=lambda t: t[1], reverse=True)
        over_target = [{
            'id': str(d.id),
            'name_en': d.name_en,
            'name_ar': d.name_ar,
            'branch': (d.branch_ref.name_en if d.branch_ref_id else ''),
            'food_cost_pct': str(f),
            'cost': str(d.cost),
            'selling_price': str(d.selling_price) if d.selling_price is not None else None,
        } for d, f in over_sorted[:12]]

        # ── per-branch menu health ──────────────────────────────────────
        menus = {m.branch_id: m for m in menu_qs}
        by_branch = {}
        for d, f in fcps:
            if d.branch_ref_id:
                by_branch.setdefault(d.branch_ref_id, []).append(f)
        branch_health = []
        for b in branch_qs:
            branch_fcps = [x for x in by_branch.get(b.id, []) if x is not None]
            menu = menus.get(b.id)
            trend = []
            if menu:
                for snap in menu.snapshots.prefetch_related('lines').order_by('created_at')[:12]:
                    line_fcps = [_dec(l.food_cost_pct) for l in snap.lines.all()]
                    line_fcps = [x for x in line_fcps if x is not None]
                    trend.append({
                        'label': snap.label or snap.created_at.strftime('%d %b'),
                        'date': snap.created_at.isoformat(),
                        'avg_food_cost_pct': str((sum(line_fcps) / len(line_fcps)).quantize(Decimal('0.01'))) if line_fcps else None,
                    })
            branch_health.append({
                'branch_id': str(b.id),
                'name_en': b.name_en,
                'name_ar': b.name_ar,
                'menu_id': str(menu.id) if menu else None,
                'dishes': len(by_branch.get(b.id, [])),
                'avg_food_cost_pct': str((sum(branch_fcps) / len(branch_fcps)).quantize(Decimal('0.01'))) if branch_fcps else None,
                'over_target': sum(1 for x in branch_fcps if x > TARGET_PCT),
                'last_snapshot_at': menu.last_snapshot_at.isoformat() if menu and menu.last_snapshot_at else None,
                'trend': trend,
            })

        # ── recent activity (both recipe types, newest first) ───────────
        scoped_dish_ids = None if (access.is_superuser or branch_scope is ALL) else [d.id for d in dishes]
        dish_logs = DishRecipeActivityLog.objects.select_related('recipe').order_by('-created_at')
        if scoped_dish_ids is not None:
            dish_logs = dish_logs.filter(recipe_id__in=scoped_dish_ids)
        dish_logs = dish_logs[:12]
        # production recipes aren't branch-scoped; only show them to users who can see production
        prod_logs = (ProductionRecipeActivityLog.objects.select_related('recipe').order_by('-created_at')[:12]
                     if access.can('production.view') else [])
        merged = sorted(
            chain(
                (('dish', l) for l in dish_logs),
                (('production', l) for l in prod_logs),
            ),
            key=lambda t: t[1].created_at, reverse=True,
        )[:12]
        recent_activity = [{
            'id': str(l.id),
            'kind': kind,
            'action': l.action_type,
            'action_display': l.get_action_type_display(),
            'description': l.description,
            'recipe_id': str(l.recipe_id),
            'recipe_name': l.recipe.name_en,
            'changed_by': l.changed_by or None,
            'created_at': l.created_at.isoformat(),
        } for kind, l in merged]

        # ── company cost trend (last ~12 snapshots, in scope) ──────────
        cost_trend = []
        for snap in (snap_qs.prefetch_related('lines').order_by('-created_at')[:12])[::-1]:
            lines = list(snap.lines.all())
            line_fcps = [x for x in (_dec(l.food_cost_pct) for l in lines) if x is not None]
            total_cost = sum((Decimal(l.cost) for l in lines), Decimal('0'))
            cost_trend.append({
                'label': f'{snap.menu.branch.name_en} · {snap.created_at.strftime("%d %b")}',
                'date': snap.created_at.isoformat(),
                'avg_food_cost_pct': str((sum(line_fcps) / len(line_fcps)).quantize(Decimal('0.01'))) if line_fcps else None,
                'total_cost': str(total_cost.quantize(Decimal('0.001'))),
            })

        payload = {
            'target_pct': str(TARGET_PCT),
            'totals': {
                'dishes': len(dishes),
                'production_recipes': (ProductionRecipe.objects.filter(is_current=True).count()
                                       if access.can('production.view') else 0),
                'menus': len(menus),
                'standards': DishStandard.objects.count() if access.can('standard.view') else 0,
                'branches': branch_qs.count(),
            },
            'food_cost': {
                'avg_pct': str(avg_pct) if avg_pct is not None else None,
                'over_target': len(over),
                'priced': len(rated),
            },
            'attention': {'count': len(attention), 'items': attention[:8]},
            'over_target': over_target,
            'branch_health': branch_health,
            'recent_activity': recent_activity,
            'cost_trend': cost_trend,
        }

        if not show_cost:
            payload['food_cost'] = {'avg_pct': None, 'over_target': payload['food_cost']['over_target'], 'priced': 0}
            for row in payload['over_target']:
                row['cost'] = row['selling_price'] = row['food_cost_pct'] = None
            for row in payload['branch_health']:
                row['avg_food_cost_pct'] = None
                row['trend'] = [dict(p, avg_food_cost_pct=None) for p in row['trend']]
            for row in payload['cost_trend']:
                row['avg_food_cost_pct'] = row['total_cost'] = None

        return Response(payload)


def _choice_links(dish_qs):
    """{base dish id: (forced, {variant dish ids})} for dishes sold with a choice
    of variant recipe."""
    links = {}
    rows = (DishModifierGroup.objects
            .filter(dish__in=dish_qs, group__options__kind=ModifierOptionKind.TYPE,
                    group__options__variant_recipe__isnull=False)
            .values_list('dish_id', 'default_role', 'group__options__variant_recipe_id'))
    for dish_id, role, variant_id in rows:
        forced, variants = links.get(dish_id, (False, set()))
        variants.add(variant_id)
        links[dish_id] = (forced or role == ModifierRole.FORCED, variants)
    return links


def _sellable_groups(dishes, links):
    """Split a branch's dishes into what a customer can order: each group is one
    dish, or the choices of one dish. A variant with a POS name of its own is
    sold on its own, and one shared by several bases belongs to none of them —
    both stay single. The base of a forced choice is dropped from its group (it
    can't be ordered without a choice) unless it is itself one of the choices."""
    by_id = {d.id: d for d in dishes}
    bases_of = {}
    for base_id, (_forced, variants) in links.items():
        if base_id in by_id:
            for v in variants - {base_id}:
                bases_of.setdefault(v, set()).add(base_id)

    def belongs(v, base_id):
        d, base = by_id.get(v), by_id[base_id]
        return (d is not None and bases_of[v] == {base_id} and v not in links
                and (not d.pos_item_name or d.pos_item_name == base.pos_item_name))

    groups, grouped = [], set()
    for base_id, (forced, variants) in links.items():
        if base_id not in by_id:
            continue
        members = [by_id[v] for v in variants - {base_id} if belongs(v, base_id)]
        if not members:
            continue
        grouped.update(d.id for d in members)
        grouped.add(base_id)
        if not forced or base_id in variants:
            members.append(by_id[base_id])
        groups.append(members)
    return groups + [[d] for d in dishes if d.id not in grouped]


class BranchFoodCostView(APIView):
    """
    Per-branch total food cost for the Dish Recipes list.

    Weighted, not averaged: sum(cost) / sum(selling price) over every current
    dish of that branch that has both a price and a cost — i.e. "if we sold one
    of everything on this branch's list, what share of the takings is food".
    A dish with no price or a zero cost is left out of the sums and counted in
    `unpriced` / `uncosted`, so a gap never silently drags the % down.

    Two things on the list are not dishes of their own:
      - recipes in a modifier category (`MenuCategory.is_modifier`) are portions
        the dish already carries — left out, counted in `modifiers`;
      - the choices of one dish (`type` options → `variant_recipe`, e.g. Lomo
        Saltado with Angus / Brisket / Short Ribs) count as ONE dish, at the
        average cost and price of its choices — counted in `choices`.
    """
    permission_classes = [capability_required(default='costing.view')]

    def get(self, request):
        access = access_for(request)
        branch_scope = access.scope.branch_ids
        dish_qs = DishRecipe.objects.filter(is_current=True, branch_ref__isnull=False)
        branch_qs = Branch.objects.all()
        if not access.is_superuser and branch_scope is not ALL:
            ids = list(branch_scope)
            dish_qs = dish_qs.filter(branch_ref_id__in=ids) if ids else dish_qs.none()
            branch_qs = branch_qs.filter(id__in=ids) if ids else branch_qs.none()

        by_branch = {}
        for d in (dish_qs.select_related('category')
                  .only('branch_ref_id', 'cost', 'selling_price', 'pos_item_name', 'category__is_modifier')):
            by_branch.setdefault(d.branch_ref_id, []).append(d)
        links = _choice_links(dish_qs)

        rows = []
        for b in branch_qs:
            dishes = by_branch.get(b.id, [])
            if not dishes:
                continue
            menu_dishes = [d for d in dishes if not (d.category_id and d.category.is_modifier)]
            groups = _sellable_groups(menu_dishes, links)
            total_cost = total_price = Decimal('0')
            priced = unpriced = uncosted = 0
            for group in groups:
                with_price = [d for d in group if (_dec(d.selling_price) or 0) > 0]
                usable = [d for d in with_price if (_dec(d.cost) or 0) > 0]
                if not with_price:
                    unpriced += 1
                elif not usable:
                    uncosted += 1
                else:
                    priced += 1
                    total_cost += sum(d.cost for d in usable) / len(usable)
                    total_price += sum(d.selling_price for d in usable) / len(usable)
            rows.append({
                'branch_id': str(b.id),
                'name_en': b.name_en,
                'name_ar': b.name_ar,
                'dishes': len(groups),
                'modifiers': len(dishes) - len(menu_dishes),
                'choices': sum(len(g) for g in groups if len(g) > 1),
                'priced': priced,
                'unpriced': unpriced,
                'uncosted': uncosted,
                'total_cost': str(total_cost.quantize(Decimal('0.001'))),
                'total_price': str(total_price.quantize(Decimal('0.001'))),
                'food_cost_pct': (str((total_cost / total_price * 100).quantize(Decimal('0.01')))
                                  if total_price > 0 else None),
            })
        return Response({'target_pct': str(TARGET_PCT), 'branches': rows})
