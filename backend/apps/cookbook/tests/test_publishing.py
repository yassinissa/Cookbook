"""
Publish a Cookbook recipe to inventory-platform: SKU/unit resolution,
POST-then-PATCH, warnings vs hard failures, capability gate.

The inventory-platform client is faked — nothing here touches the network.
"""
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import Capability, Role
from apps.cookbook.models import (
    Branch, DishRecipe, DishRecipeIngredient, PrepKitchen, ProductionRecipe,
    ProductionRecipeIngredient, Section, UnitScale,
)
from apps.integrations.inventory_client import InventoryAPIError

User = get_user_model()


class FakeClient:
    """Stand-in for InventoryClient. Records the last recipe payload."""
    def __init__(self, *, items=None, units=None, fail=False, patch_404=False):
        self._items = items if items is not None else [
            {'id': 'itm-1', 'sku': 'B41'}, {'id': 'itm-2', 'sku': 'B2050'},
            {'id': 'itm-out', 'sku': 'PR-TOUM'},
        ]
        self._units = units if units is not None else [
            {'id': 'u-g', 'code': 'g'}, {'id': 'u-ml', 'code': 'ml'}, {'id': 'u-kg', 'code': 'Kg'},
        ]
        self.fail = fail
        self.patch_404 = patch_404
        self.calls = []

    def get_items(self):
        return self._items

    def get_units(self):
        return self._units

    def _record(self, verb, payload):
        self.calls.append((verb, payload))
        if self.patch_404 and verb.startswith('update_'):
            raise InventoryAPIError('PATCH /recipes/dish/x/ failed: 404 {"detail":"not found"}',
                                    status_code=404)
        if self.fail:
            raise InventoryAPIError('POST /recipes/dish/ failed: 400 {"name_en": ["exists"]}',
                                    status_code=400)
        # the platform's write serializers do not echo `id`
        return {k: payload.get(k) for k in ('name_en', 'name_ar', 'pos_item_name', 'notes')}

    def create_dish_recipe(self, payload):        return self._record('create_dish', payload)
    def update_dish_recipe(self, rid, payload):   return self._record(f'update_dish:{rid}', payload)
    def create_production_recipe(self, payload):  return self._record('create_prod', payload)
    def update_production_recipe(self, rid, p):   return self._record(f'update_prod:{rid}', p)

    def find_dish_recipe(self, name_en, brand=''):
        return {'id': 'inv-999', 'name_en': name_en, 'is_current': True}

    def find_production_recipe(self, name_en, prep_kitchen_id):
        return {'id': 'inv-999', 'name_en': name_en, 'prep_kitchen': prep_kitchen_id, 'is_current': True}


def patch_client(fake):
    return mock.patch('apps.cookbook.publishing.InventoryClient', return_value=fake)


class DishPublishTests(APITestCase):
    def setUp(self):
        self.g = UnitScale.objects.create(code='g', description='g', dimension='mass', factor_to_canonical=1)
        self.ml = UnitScale.objects.create(code='ml', description='ml', dimension='volume', factor_to_canonical=1)
        self.section = Section.objects.create(name='Cold', avg_monthly_salary=Decimal('285'))
        self.branch = Branch.objects.create(name_en='Salmiya', sort_order=1)
        self.dish = DishRecipe.objects.create(
            name_en='Toum Dip', recipe_code='D1', branch_ref=self.branch, section=self.section,
            selling_price=Decimal('2.500'), cost=Decimal('0.8'))
        DishRecipeIngredient.objects.create(recipe=self.dish, order=1, item_sku='B41',
                                            item_name_snapshot='Garlic', quantity=Decimal('500'), unit=self.g)
        DishRecipeIngredient.objects.create(recipe=self.dish, order=2, item_sku='B2050',
                                            item_name_snapshot='Lemon', quantity=Decimal('180'), unit=self.ml)

        self.admin = User.objects.create_superuser('boss', password='x')
        self.client = APIClient(HTTP_ACCEPT='application/json')
        self.client.force_authenticate(self.admin)

    def test_first_publish_posts_and_stores_the_id(self):
        DishRecipe.objects.filter(pk=self.dish.pk).update(expected_waste_pct=Decimal('5.00'))
        fake = FakeClient()
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['inventory_recipe_id'], 'inv-999')
        self.assertIsNotNone(r.data['published_at'])
        self.assertEqual(r.data['_publish']['warnings'], [])

        verb, payload = fake.calls[0]
        self.assertEqual(verb, 'create_dish')
        self.assertEqual(payload['name_en'], 'Toum Dip')
        self.assertEqual(payload['brand'], 'salmiya')   # from branch_ref.slug
        self.assertEqual(payload['pos_item_name'], 'Toum Dip')
        self.assertEqual(Decimal(payload['waste_pct']), Decimal('5'))   # for inventory's menu engineering cost
        self.assertEqual(payload['ingredients'], [
            {'item': 'itm-1', 'quantity': '500.000', 'unit': 'u-g'},
            {'item': 'itm-2', 'quantity': '180.000', 'unit': 'u-ml'},
        ])
        self.dish.refresh_from_db()
        self.assertEqual(self.dish.inventory_recipe_id, 'inv-999')
        self.assertEqual(self.dish.publish_error, '')
        self.assertTrue(self.dish.activity_log.filter(action_type='published').exists())

    def test_second_publish_patches(self):
        self.dish.inventory_recipe_id = 'inv-42'
        self.dish.save(update_fields=['inventory_recipe_id'])
        fake = FakeClient()
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(fake.calls[0][0], 'update_dish:inv-42')

    def test_patch_404_falls_back_to_a_fresh_create(self):
        # the linked recipe was deleted on inventory-platform
        self.dish.inventory_recipe_id = 'inv-gone'
        self.dish.save(update_fields=['inventory_recipe_id'])
        fake = FakeClient(patch_404=True)
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([v for v, _ in fake.calls][:2], ['update_dish:inv-gone', 'create_dish'])
        self.dish.refresh_from_db()
        self.assertEqual(self.dish.inventory_recipe_id, 'inv-999')   # re-linked
        self.assertEqual(self.dish.publish_error, '')

    def test_unit_codes_are_resolved_across_spelling_differences(self):
        # Cookbook spells units Kg / Tbs / Pcs; inventory-platform kg / tbsp / pcs.
        kg = UnitScale.objects.create(code='Kg', description='Kg', dimension='mass', factor_to_canonical=1000)
        tbs = UnitScale.objects.create(code='Tbs', description='Tbs', dimension='volume', factor_to_canonical=15)
        DishRecipeIngredient.objects.filter(recipe=self.dish, order=1).update(unit=kg)
        DishRecipeIngredient.objects.filter(recipe=self.dish, order=2).update(unit=tbs)
        fake = FakeClient(units=[
            {'id': 'u-kg', 'code': 'kg'}, {'id': 'u-tbsp', 'code': 'tbsp'}, {'id': 'u-pcs', 'code': 'pcs'},
        ])
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['_publish']['warnings'], [])          # nothing fell back
        self.assertEqual(fake.calls[0][1]['ingredients'], [
            {'item': 'itm-1', 'quantity': '500.000', 'unit': 'u-kg'},
            {'item': 'itm-2', 'quantity': '180.000', 'unit': 'u-tbsp'},
        ])

    def test_unknown_sku_is_a_warning_not_a_failure(self):
        DishRecipeIngredient.objects.create(recipe=self.dish, order=3, item_sku='GHOST',
                                            item_name_snapshot='Mystery', quantity=Decimal('1'), unit=self.g)
        fake = FakeClient()
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(any('GHOST' in w for w in r.data['_publish']['warnings']))
        self.assertEqual(len(fake.calls[0][1]['ingredients']), 2)   # ghost line dropped

    def test_publish_without_branch_is_rejected(self):
        # inventory-platform scopes DishRecipe identity by (brand, name) — a
        # dish with no branch_ref has no brand key to publish under, and
        # publishing it anyway risks colliding with another brand's recipe.
        self.dish.branch_ref = None
        self.dish.save(update_fields=['branch_ref'])
        fake = FakeClient()
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        self.assertEqual(r.status_code, 502)
        self.assertIn('branch', r.data['detail'].lower())
        self.assertEqual(fake.calls, [])   # never reached the platform

    def test_platform_rejection_is_502_and_records_the_error(self):
        fake = FakeClient(fail=True)
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        self.assertEqual(r.status_code, 502)
        self.dish.refresh_from_db()
        self.assertIn('exists', self.dish.publish_error)
        self.assertEqual(self.dish.inventory_recipe_id, '')

    def test_publish_needs_the_capability(self):
        cook = User.objects.create_user('cook', password='x')
        p = cook.profile
        p.role = Role.objects.get(name='Restaurant Cook')
        p.scope_overridden = True
        p.save()
        p.branches.set([self.branch])
        p.extra_capabilities.set(Capability.objects.filter(code='dish.view'))
        c = APIClient(HTTP_ACCEPT='application/json')
        c.force_authenticate(cook)
        with patch_client(FakeClient()):
            r = c.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        self.assertEqual(r.status_code, 403)

    def test_publish_stale_flag_after_edit(self):
        from datetime import timedelta
        from django.utils import timezone

        fake = FakeClient()
        with patch_client(fake):
            self.client.post(f'/api/cookbook/dish-recipes/{self.dish.id}/publish/')
        detail = self.client.get(f'/api/cookbook/dish-recipes/{self.dish.id}/').data
        self.assertFalse(detail['publish_stale'])   # fresh publish

        # simulate a publish an hour ago, then an edit now
        DishRecipe.objects.filter(pk=self.dish.pk).update(
            published_at=timezone.now() - timedelta(hours=1))
        self.dish.refresh_from_db()
        self.dish.notes = 'tweaked'
        self.dish.save()
        detail = self.client.get(f'/api/cookbook/dish-recipes/{self.dish.id}/').data
        self.assertTrue(detail['publish_stale'])


class ProductionPublishTests(APITestCase):
    def setUp(self):
        self.g = UnitScale.objects.create(code='g', description='g', dimension='mass', factor_to_canonical=1)
        self.kg = UnitScale.objects.create(code='Kg', description='Kg', dimension='mass', factor_to_canonical=1000)
        self.section = Section.objects.create(name='Sauce', avg_monthly_salary=Decimal('300'))
        self.pk = PrepKitchen.objects.get(name_en='Sauce')
        self.pk.inventory_store_id = 'store-77'
        self.pk.save(update_fields=['inventory_store_id'])

        self.recipe = ProductionRecipe.objects.create(
            name_en='Toum', recipe_code='P1', prep_kitchen_ref=self.pk, section=self.section,
            output_item_sku='PR-TOUM', output_qty=Decimal('2.400'), output_unit=self.kg, cost=Decimal('0.5'))
        ProductionRecipeIngredient.objects.create(recipe=self.recipe, order=1, item_sku='B41',
                                                  item_name_snapshot='Garlic', quantity=Decimal('500'), unit=self.g)

        self.admin = User.objects.create_superuser('boss', password='x')
        self.client = APIClient(HTTP_ACCEPT='application/json')
        self.client.force_authenticate(self.admin)

    def test_publish_resolves_prep_kitchen_and_output_item(self):
        fake = FakeClient()
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/production-recipes/{self.recipe.id}/publish/')
        self.assertEqual(r.status_code, 200, r.data)
        verb, payload = fake.calls[0]
        self.assertEqual(verb, 'create_prod')
        self.assertEqual(payload['prep_kitchen'], 'store-77')
        self.assertEqual(payload['output_item'], 'itm-out')
        self.assertEqual(payload['output_qty'], '2.400')

    def test_missing_output_item_is_502(self):
        self.recipe.output_item_sku = 'PR-NOTREAL'
        self.recipe.save(update_fields=['output_item_sku'])
        with patch_client(FakeClient()):
            r = self.client.post(f'/api/cookbook/production-recipes/{self.recipe.id}/publish/')
        self.assertEqual(r.status_code, 502)
        self.assertIn('PR-NOTREAL', r.data['detail'])

    def test_unlinked_prep_kitchen_is_502(self):
        self.pk.inventory_store_id = ''
        self.pk.save(update_fields=['inventory_store_id'])
        with patch_client(FakeClient()):
            r = self.client.post(f'/api/cookbook/production-recipes/{self.recipe.id}/publish/')
        self.assertEqual(r.status_code, 502)
        self.assertIn('prep kitchen', r.data['detail'].lower())


class BranchPrepFakeClient(FakeClient):
    def create_branch_prep_recipe(self, payload):  return self._record('create_branch_prep', payload)
    def update_branch_prep_recipe(self, rid, p):   return self._record(f'update_branch_prep:{rid}', p)

    def find_branch_prep_recipe(self, name_en, brand):
        return {'id': 'bp-1', 'name_en': name_en, 'brand': brand, 'is_current': True}


class BranchPrepPublishTests(APITestCase):
    """kind='branch_prep': a restaurant makes it itself — published under the
    brand to /recipes/branch-prep/, never to a prep kitchen."""
    def setUp(self):
        self.g = UnitScale.objects.create(code='g', description='g', dimension='mass', factor_to_canonical=1)
        self.kg = UnitScale.objects.create(code='Kg', description='Kg', dimension='mass', factor_to_canonical=1000)
        self.brand = Branch.objects.create(name_en='Test Brand WnR', slug='wnr-test')
        self.recipe = ProductionRecipe.objects.create(
            name_en='Guacamole', recipe_code='BP1', kind=ProductionRecipe.KIND_BRANCH_PREP,
            branch_ref=self.brand, output_item_sku='PR-TOUM', output_qty=Decimal('1.000'),
            output_unit=self.kg, cost=Decimal('0.5'))
        ProductionRecipeIngredient.objects.create(recipe=self.recipe, order=1, item_sku='B41',
                                                  item_name_snapshot='Avocado', quantity=Decimal('800'), unit=self.g)
        self.recipe.steps.create(step_number=2, instruction='Add onion')
        self.recipe.steps.create(step_number=1, instruction='Mash avocado')
        self.admin = User.objects.create_superuser('boss', password='x')
        self.client = APIClient(HTTP_ACCEPT='application/json')
        self.client.force_authenticate(self.admin)

    def test_publishes_to_branch_prep_under_brand_with_method(self):
        fake = BranchPrepFakeClient()
        with patch_client(fake):
            r = self.client.post(f'/api/cookbook/production-recipes/{self.recipe.id}/publish/')
        self.assertEqual(r.status_code, 200, r.data)
        verb, payload = fake.calls[0]
        self.assertEqual(verb, 'create_branch_prep')
        self.assertEqual(payload['brand'], 'wnr-test')
        self.assertEqual(payload['method_en'], 'Mash avocado\nAdd onion')
        self.assertNotIn('prep_kitchen', payload)
        self.assertEqual(payload['ingredients'][0]['item'], 'itm-1')
        self.recipe.refresh_from_db()
        self.assertEqual(self.recipe.inventory_recipe_id, 'bp-1')

    def test_branch_prep_needs_a_brand(self):
        r = self.client.patch(f'/api/cookbook/production-recipes/{self.recipe.id}/',
                              {'kind': 'branch_prep', 'branch_ref': None}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('branch_ref', r.data)

    def test_switching_to_branch_prep_clears_prep_kitchen(self):
        pk = PrepKitchen.objects.get(name_en='Sauce')
        rec = ProductionRecipe.objects.create(
            name_en='Pico', recipe_code='P9', prep_kitchen_ref=pk, output_item_sku='PR-TOUM',
            output_qty=Decimal('1'), output_unit=self.kg)
        r = self.client.patch(f'/api/cookbook/production-recipes/{rec.id}/',
                              {'kind': 'branch_prep', 'branch_ref': str(self.brand.id)}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        rec.refresh_from_db()
        self.assertEqual(rec.kind, 'branch_prep')
        self.assertIsNone(rec.prep_kitchen_ref)
