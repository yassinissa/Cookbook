"""GET /api/cookbook/branch-food-cost/ — the per-branch total on the Dish Recipes list."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import Role
from apps.cookbook.models import (
    Branch, DishModifierGroup, DishRecipe, MenuCategory, ModifierGroup, ModifierOption,
)

User = get_user_model()
URL = '/api/cookbook/branch-food-cost/'


def make_dish(name, code, *, cost, price, branch, is_current=True):
    return DishRecipe.objects.create(
        name_en=name, recipe_code=code, branch_ref=branch, is_current=is_current,
        cost=Decimal(cost), selling_price=Decimal(price) if price is not None else None,
    )


def api(user):
    c = APIClient(HTTP_ACCEPT='application/json')
    c.force_authenticate(user)
    return c


def scoped_user(username, role_name, branches):
    u = User.objects.create_user(username, password='x')
    u.profile.role = Role.objects.get(name=role_name)
    u.profile.scope_overridden = True
    u.profile.save()
    u.profile.branches.set(branches)
    return u


class BranchFoodCostApiTests(APITestCase):
    def setUp(self):
        self.dine = Branch.objects.create(name_en='Dine', sort_order=1)
        self.luma = Branch.objects.create(name_en='Luma', sort_order=2)
        Branch.objects.create(name_en='Empty', sort_order=3)
        make_dish('Tikka', 'D1', cost='3.000', price='6.000', branch=self.dine)
        make_dish('Tabbouleh', 'D2', cost='1.000', price='4.000', branch=self.dine)
        make_dish('No price', 'D3', cost='2.000', price=None, branch=self.dine)
        make_dish('Not costed', 'D4', cost='0', price='5.000', branch=self.dine)
        make_dish('Old version', 'D5', cost='9.000', price='1.000', branch=self.dine, is_current=False)
        make_dish('Fattoush', 'L1', cost='2.000', price='4.000', branch=self.luma)
        self.admin = User.objects.create_superuser('boss', password='x')

    def test_weighted_total_per_branch_skips_gaps(self):
        resp = api(self.admin).get(URL)
        self.assertEqual(resp.status_code, 200)
        rows = {r['name_en']: r for r in resp.data['branches']}
        self.assertEqual(list(rows), ['Dine', 'Luma'])   # branch order; no row for a branch without dishes
        dine = rows['Dine']
        # (3 + 1) / (6 + 4) — not the 37.5% mean of 50% and 25%
        self.assertEqual(dine['food_cost_pct'], '40.00')
        self.assertEqual(dine['total_cost'], '4.000')
        self.assertEqual(dine['total_price'], '10.000')
        self.assertEqual((dine['dishes'], dine['priced'], dine['unpriced'], dine['uncosted']), (4, 2, 1, 1))
        self.assertEqual(rows['Luma']['food_cost_pct'], '50.00')
        self.assertEqual(resp.data['target_pct'], '30')

    def test_branch_with_nothing_priced_has_no_pct(self):
        DishRecipe.objects.filter(branch_ref=self.luma).update(selling_price=None)
        rows = {r['name_en']: r for r in api(self.admin).get(URL).data['branches']}
        self.assertIsNone(rows['Luma']['food_cost_pct'])
        self.assertEqual(rows['Luma']['unpriced'], 1)

    def test_scoped_user_sees_only_their_branch(self):
        u = scoped_user('cc', 'Cost Controller', [self.luma])
        resp = api(u).get(URL)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r['name_en'] for r in resp.data['branches']], ['Luma'])

    def test_requires_costing_view(self):
        u = scoped_user('staff', 'Branch Staff', [self.dine])   # dish.view, no costing.view
        self.assertEqual(api(u).get(URL).status_code, 403)


class BranchFoodCostChoicesTests(APITestCase):
    """Modifier recipes are left out; the choices of one dish count once."""

    def setUp(self):
        self.luma = Branch.objects.create(name_en='Luma Test')
        self.admin = User.objects.create_superuser('boss', password='x')
        make_dish('Salad', 'S', cost='1.000', price='5.000', branch=self.luma)

    def row(self):
        resp = api(self.admin).get(URL)
        return next(r for r in resp.data['branches'] if r['name_en'] == 'Luma Test')

    def choice(self, base, variants, role='forced'):
        g = ModifierGroup.objects.create(name_en=f'{base.name_en} choice')
        for v in variants:
            ModifierOption.objects.create(group=g, name_en=v.name_en, kind='type', variant_recipe=v)
        DishModifierGroup.objects.create(dish=base, group=g, default_role=role)

    def lomo(self, base_price=None):
        base = make_dish('Lomo', 'LB', cost='0.500', price=base_price, branch=self.luma)
        angus = make_dish('Lomo - Angus', 'LA', cost='4.000', price='9.000', branch=self.luma)
        ribs = make_dish('Lomo - Ribs', 'LR', cost='6.000', price='8.000', branch=self.luma)
        return base, angus, ribs

    def test_modifier_category_is_left_out(self):
        cat = MenuCategory.objects.create(name='Mods test', is_modifier=True)
        make_dish('Angus Beef', 'M', cost='4.000', price='9.000', branch=self.luma)
        DishRecipe.objects.filter(recipe_code='M').update(category=cat)
        r = self.row()
        self.assertEqual((r['dishes'], r['modifiers'], r['food_cost_pct']), (1, 1, '20.00'))

    def test_choices_count_once_at_their_average(self):
        base, angus, ribs = self.lomo()
        self.choice(base, [angus, ribs])
        r = self.row()
        # salad 1/5 + lomo 5/8.5 — the base itself is never sold alone
        self.assertEqual((r['total_cost'], r['total_price']), ('6.000', '13.500'))
        self.assertEqual((r['dishes'], r['choices'], r['priced'], r['unpriced']), (2, 2, 2, 0))

    def test_forced_base_price_is_ignored_but_an_optional_base_is_a_choice(self):
        base, angus, ribs = self.lomo(base_price='3.000')
        self.choice(base, [angus, ribs])
        self.assertEqual(self.row()['total_cost'], '6.000')
        DishModifierGroup.objects.update(default_role='optional')
        self.assertEqual(self.row()['total_cost'], '4.500')   # 1 + (0.5 + 4 + 6) / 3

    def test_unpriced_choice_is_not_averaged_in(self):
        base, angus, ribs = self.lomo()
        self.choice(base, [angus, ribs])
        DishRecipe.objects.filter(id=ribs.id).update(selling_price=None)
        self.assertEqual(self.row()['total_cost'], '5.000')
        DishRecipe.objects.filter(id=angus.id).update(selling_price=None)
        r = self.row()
        self.assertEqual((r['dishes'], r['priced'], r['unpriced']), (2, 1, 1))

    def test_dish_sold_on_its_own_or_shared_by_two_bases_stays_single(self):
        base, angus, ribs = self.lomo()
        DishRecipe.objects.filter(id=ribs.id).update(pos_item_name='RIBS')
        self.choice(base, [angus, ribs])
        r = self.row()
        self.assertEqual((r['dishes'], r['total_cost']), (3, '11.000'))   # salad, lomo (angus), ribs
        other = make_dish('Combo', 'CB', cost='0.500', price=None, branch=self.luma)
        self.choice(other, [angus])
        r = self.row()
        self.assertEqual((r['total_cost'], r['choices']), ('11.000', 0))
