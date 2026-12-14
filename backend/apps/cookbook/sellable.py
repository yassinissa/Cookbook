"""
What a branch actually sells, out of everything on its recipe list. Shared by
the branch food-cost figures and the menu builder so the two always agree.
"""
from .models import DishModifierGroup, DishRecipe, ModifierOptionKind, ModifierRole


def choice_links(dish_qs):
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


def sellable_groups(dishes, links):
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


def menu_dishes(branch):
    """The branch's current dishes that belong on its menu, in name order.

    Recipes in a modifier category are portions of a dish, not dishes. For a
    dish sold by choice (Lomo Saltado with Angus / Brisket) the priced choices
    go on the menu and an unpriced base does not: a line without a price has no
    food cost and nothing to show a customer.
    """
    qs = DishRecipe.objects.filter(is_current=True, branch_ref=branch)
    dishes = [d for d in qs.select_related('category').order_by('name_en', 'id')
              if not (d.category_id and d.category.is_modifier)]
    keep = set()
    for group in sellable_groups(dishes, choice_links(qs)):
        priced = [d for d in group if d.selling_price]
        keep.update(d.id for d in (priced or group))
    return [d for d in dishes if d.id in keep]
