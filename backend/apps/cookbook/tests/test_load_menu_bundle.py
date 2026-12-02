"""
`manage.py load_menu_bundle` — loads a brand's dishes, category/section lists
and POS modifier groups through the API. Pins: dry run keeps nothing, a commit
creates everything with the variant / add-on links intact, a shared category
is copied rather than taken from the other brands, and re-running the same
bundle makes no new versions.
"""
import io
import json
from unittest import mock
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from apps.cookbook.models import (
    Branch, DishModifierGroup, DishRecipe, MenuCategory, ModifierGroup, Section,
)
from .support import fake_inventory_items, make_units

User = get_user_model()


def _line(sku, qty, unit, order=1):
    return {'order': order, 'item_sku': sku, 'item_name_snapshot': sku.title(),
            'prep_note': '', 'quantity': qty, 'unit': unit}


def _dish(key, name, *, pos='', price=None, category='Carne X', lines=(), steps=()):
    return {'key': key, 'name_en': name, 'name_ar': '', 'pos_item_name': pos, 'selling_price': price,
            'category': category, 'section': 'Grill Y', 'prep_time_minutes': 5,
            'expected_waste_pct': 1.0, 'include_labor_cost': False, 'taste_profile': 'Rice | Beef',
            'notes': 'from the test', 'ingredients': list(lines),
            'steps': [{'step_number': i + 1, 'instruction': s} for i, s in enumerate(steps)]}


BUNDLE = {
    'branch': 'luma-t',
    'categories': [{'name': 'Carne X', 'name_ar': 'لحم'}, {'name': 'Sides Shared', 'name_ar': ''}],
    'sections': ['Grill Y'],
    'dishes': [
        _dish('Lomo - Angus', 'Lomo - Angus', price=9.3,
              lines=[_line('BEEF', 220, 'g'), _line('RICE', 100, 'g', 2)], steps=['Sear', 'Plate']),
        _dish('Lomo', 'Lomo', pos='Lomo/لومو', lines=[_line('RICE', 100, 'g')], steps=['Plate']),
        _dish('Fries', 'Fries', pos='Fries/بطاطا', price=1.5, category='Sides Shared',
              lines=[_line('POTATO', 150, 'g')]),
    ],
    'groups': [{'name_en': 'Luma-T-Lomo-Beef', 'name_ar': '', 'options': [
        {'name_en': 'Angus Beef', 'name_ar': '', 'price_delta': 9.1, 'kind': 'type',
         'pos_mods_string': 'Angus Beef', 'no_consumption_impact': False, 'variant_key': 'Lomo - Angus',
         'deltas': []},
        {'name_en': 'Mango', 'name_ar': '', 'price_delta': 0.75, 'kind': 'addon', 'pos_mods_string': 'Mango',
         'no_consumption_impact': False, 'variant_key': None,
         'deltas': [{'item_sku': 'MANGO', 'item_name_snapshot': 'Mango', 'quantity': 45, 'unit': 'g',
                     'direction': 'add'}]},
        {'name_en': 'Medium', 'name_ar': '', 'price_delta': 0, 'kind': 'instruction', 'pos_mods_string': 'Medium',
         'no_consumption_impact': True, 'variant_key': None, 'deltas': []},
    ]}],
    'attach': [{'dish': 'Lomo', 'groups': [{'group': 'Luma-T-Lomo-Beef', 'default_role': 'forced'}]}],
}


class LoadMenuBundleTests(TestCase):
    def setUp(self):
        make_units()
        self.luma = Branch.objects.create(name_en='LumaT', slug='luma-t')
        other = Branch.objects.create(name_en='Other', slug='other-t')
        Section.objects.create(name='Grill Y').branches.add(other)    # owned by another brand
        self.shared = MenuCategory.objects.create(name='Sides Shared')  # no brand: everyone's
        User.objects.create_superuser('boss', password='x')
        fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(BUNDLE, fh, ensure_ascii=False)
        fh.close()
        self.path = fh.name

    def _run(self, *args):
        out = io.StringIO()
        with fake_inventory_items([]):
            call_command('load_menu_bundle', self.path, *args, stdout=out)
        return out.getvalue()

    def test_dry_run_keeps_nothing(self):
        out = self._run()
        self.assertIn('dish_created         3', out)
        self.assertIn('Dry run', out)
        self.assertFalse(DishRecipe.objects.filter(branch_ref=self.luma).exists())
        self.assertFalse(ModifierGroup.objects.filter(name_en='Luma-T-Lomo-Beef').exists())

    def test_commit_loads_dishes_lists_and_modifiers(self):
        out = self._run('--commit')
        self.assertNotIn('error', out.lower())
        lomo = DishRecipe.objects.get(branch_ref=self.luma, name_en='Lomo', is_current=True)
        variant = DishRecipe.objects.get(branch_ref=self.luma, name_en='Lomo - Angus', is_current=True)
        self.assertEqual(lomo.pos_item_name, 'Lomo/لومو')
        self.assertEqual(variant.expected_waste_pct, Decimal('1.00'))
        self.assertEqual([s.instruction for s in variant.steps.order_by('step_number')], ['Sear', 'Plate'])
        self.assertEqual({(i.item_sku, i.quantity, i.unit.code) for i in variant.ingredients.all()},
                         {('BEEF', Decimal('220.000'), 'g'), ('RICE', Decimal('100.000'), 'g')})

        group = ModifierGroup.objects.get(name_en='Luma-T-Lomo-Beef')
        opts = {o.name_en: o for o in group.options.all()}
        self.assertEqual(opts['Angus Beef'].variant_recipe_id, variant.id)
        self.assertEqual([(d.item_sku, d.quantity) for d in opts['Mango'].deltas.all()],
                         [('MANGO', Decimal('45.000'))])
        self.assertTrue(opts['Medium'].no_consumption_impact)
        self.assertEqual(DishModifierGroup.objects.get(dish=lomo).default_role, 'forced')

        # the shared category stays shared; the brand gets its own copy
        self.assertFalse(self.shared.branches.exists())
        fries = DishRecipe.objects.get(branch_ref=self.luma, name_en='Fries', is_current=True)
        self.assertEqual(fries.category.name, 'Sides Shared (LumaT)')
        self.assertEqual(set(self.luma.menu_categories.values_list('name', flat=True)),
                         {'Carne X', 'Sides Shared (LumaT)'})
        self.assertTrue(self.luma.sections.filter(name='Grill Y').exists())
        self.assertTrue(Section.objects.get(name='Grill Y').branches.filter(slug='other-t').exists())

    def test_works_behind_the_production_https_redirect(self):
        """Production sets SECURE_SSL_REDIRECT; plain-http calls would come
        back as 301s instead of reaching the views."""
        with self.settings(SECURE_SSL_REDIRECT=True):
            out = self._run('--commit')
        self.assertNotIn('error', out.lower())
        self.assertEqual(DishRecipe.objects.filter(branch_ref=self.luma, is_current=True).count(), 3)

    def test_fetches_the_inventory_catalogue_once_for_the_whole_load(self):
        from unittest import mock
        with mock.patch('apps.integrations.inventory_client.InventoryClient.get_items',
                        return_value=[]) as get_items, \
                mock.patch('apps.integrations.inventory_client.InventoryClient._login', return_value=None):
            call_command('load_menu_bundle', self.path, '--commit', stdout=io.StringIO())
        self.assertEqual(get_items.call_count, 1)     # not once per dish save

    def test_rerunning_the_same_bundle_makes_no_new_versions(self):
        self._run('--commit')
        versions = DishRecipe.objects.filter(branch_ref=self.luma).count()
        out = self._run('--commit')
        self.assertEqual(DishRecipe.objects.filter(branch_ref=self.luma).count(), versions)
        self.assertIn('dish_unchanged       3', out)
        self.assertEqual(ModifierGroup.objects.get(name_en='Luma-T-Lomo-Beef').options.count(), 3)

    def test_update_bundle_reuses_an_existing_group_without_rewriting_it(self):
        self._run('--commit')
        group = ModifierGroup.objects.get(name_en='Luma-T-Lomo-Beef')
        group.options.filter(name_en='Mango').update(price_delta=Decimal('0.900'))   # edited since the load
        update = {**BUNDLE, 'categories': BUNDLE['categories'][:1], 'groups': [],
                  'dishes': [_dish('Zushi', 'Zushi', pos='Zushi', price=3.95, lines=[_line('RICE', 80, 'g')])],
                  'attach': [{'dish': 'Zushi', 'groups': [{'group': 'Luma-T-Lomo-Beef', 'default_role': 'optional'}]}]}
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump(update, fh, ensure_ascii=False)
        out = self._run('--commit')
        self.assertNotIn('error', out.lower())
        zushi = DishRecipe.objects.get(branch_ref=self.luma, name_en='Zushi', is_current=True)
        self.assertEqual(DishModifierGroup.objects.get(dish=zushi).group_id, group.id)
        self.assertEqual(group.options.get(name_en='Mango').price_delta, Decimal('0.900'))
        self.assertEqual(set(self.luma.menu_categories.values_list('name', flat=True)),
                         {'Carne X', 'Sides Shared (LumaT)'})      # the lists only grow

    def _with_conversions(self, conversions):
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump({**BUNDLE, 'conversions': conversions}, fh, ensure_ascii=False)

    def test_conversions_only_add_lines_the_item_does_not_have(self):
        from apps.cookbook.models import ItemConversion, ItemConversionLine, UnitScale
        units = {u.code: u for u in UnitScale.objects.all()}
        ice = ItemConversion.objects.create(item_sku='ICE')
        ItemConversionLine.objects.create(item_conversion=ice, label='1 Cup', quantity=Decimal('200'), unit=units['g'])
        self._with_conversions([{'item_sku': 'ICE', 'lines': [
            {'label': '1 Cup', 'quantity': 248, 'unit': 'g'},     # hand-entered 200 g wins
            {'label': '1 Pcs', 'quantity': 15, 'unit': 'g'}]},
            {'item_sku': 'MINT', 'lines': [{'label': '1 Pcs', 'quantity': 0.18, 'unit': 'g'}]}])
        with mock.patch('apps.cookbook.views.ItemConversionViewSet._sync', return_value={'ok': True}) as sync:
            out = self._run('--commit')
        self.assertNotIn('error', out.lower())
        self.assertIn('conversion_lines_added 2', out)
        self.assertEqual(sync.call_count, 2)          # a commit pushes like the screen does
        got = {l.label: l.quantity for l in ItemConversion.objects.get(item_sku='ICE').lines.all()}
        self.assertEqual(got, {'1 Cup': Decimal('200'), '1 Pcs': Decimal('15')})
        self.assertTrue(ItemConversion.objects.filter(item_sku='MINT', lines__label='1 Pcs').exists())

    def test_dry_run_conversions_neither_stay_nor_reach_inventory(self):
        from apps.cookbook.models import ItemConversion
        self._with_conversions([{'item_sku': 'MINT', 'lines': [{'label': '1 Pcs', 'quantity': 0.18, 'unit': 'g'}]}])
        with mock.patch('apps.cookbook.publishing.sync_item_conversions') as push:
            out = self._run()
        self.assertIn('conversion_lines_added 1', out)
        push.assert_not_called()
        self.assertFalse(ItemConversion.objects.filter(item_sku='MINT').exists())

    def test_reports_each_dish_costing_issue(self):
        out = self._run()
        self.assertIn('costing issue(s) on the bundle dishes', out)
        self.assertIn('Fries: POTATO', out)      # not in the (empty) fake catalogue
