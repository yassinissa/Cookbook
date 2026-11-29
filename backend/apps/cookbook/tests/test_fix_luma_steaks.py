"""`fix_luma_steaks`: the raw steak in the recipe is deducted once. Grilled adds
nothing, smoked swaps it, and a re-publish sends exactly that."""
import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from apps.cookbook.models import (
    Branch, DishModifierGroup, DishRecipe, DishRecipeIngredient, ModifierGroup, ModifierOption,
    ModifierOptionIngredient,
)
from apps.cookbook.publishing import publish_dish_recipe
from .support import make_units
from .test_pos_publish import FakeClient

POS = 'Tenderloin Steak'


class FixLumaSteaksTests(TestCase):
    def setUp(self):
        self.g = make_units()['g']
        get_user_model().objects.create_superuser('boss', password='x')
        branch = Branch.objects.get_or_create(slug='luma', defaults={'name_en': 'Luma'})[0]
        self.dish = DishRecipe.objects.create(name_en=POS, pos_item_name=POS, branch_ref=branch)
        self.raw = DishRecipeIngredient.objects.create(
            recipe=self.dish, order=1, item_sku='B1703', item_name_snapshot='Tenderloin Steak',
            quantity=220, unit=self.g)
        self.group = ModifierGroup.objects.create(name_en='Luma-Tenderloin')
        for name, sku, qty in (('Grilled Tenderloin', 'B1703', 220), ('Smoked Tenderloin', 'B1711', 220),
                               ('Potato', 'B2009', 60)):
            option = ModifierOption.objects.create(
                group=self.group, name_en=name, kind='addon', pos_mods_string=name, price_delta=Decimal('1.5'))
            ModifierOptionIngredient.objects.create(
                option=option, item_sku=sku, item_name_snapshot=name, quantity=qty, unit=self.g, direction='add')
        DishModifierGroup.objects.create(dish=self.dish, group=self.group, default_role='forced')

    def _run(self, *args):
        out = io.StringIO()
        call_command('fix_luma_steaks', *args, stdout=out)
        return out.getvalue()

    def _state(self):
        return {o.name_en: (o.no_consumption_impact, sorted(
            (d.item_sku, int(d.quantity), d.direction) for d in o.deltas.all()))
            for o in self.group.options.all()}

    def test_dry_run_changes_nothing(self):
        before = self._state()
        self.assertIn('would set', self._run())
        self.assertEqual(self._state(), before)

    def test_commit_behind_https_redirect_then_rerun(self):
        with self.settings(SECURE_SSL_REDIRECT=True):
            self._run('--commit')
        self.assertEqual(self._state(), {
            'Grilled Tenderloin': (True, []),
            'Smoked Tenderloin': (False, [('B1703', 220, 'remove'), ('B1711', 220, 'add')]),
            'Potato': (False, [('B2009', 60, 'add')])})
        self.assertEqual(self.group.options.get(name_en='Smoked Tenderloin').price_delta, Decimal('1.5'))
        self.assertIn('already fixed', self._run('--commit'))

    def test_republish_clears_the_grilled_row_and_sends_the_swap(self):
        self._run('--commit')
        fake = FakeClient()
        fake._items = [{'id': 'raw', 'sku': 'B1703'}, {'id': 'smoked', 'sku': 'B1711'},
                       {'id': 'potato', 'sku': 'B2009'}]
        fake.remote_rows = [{'pos_item_name': POS, 'pos_modifier': 'Grilled Tenderloin', 'brand': 'luma'}]
        publish_dish_recipe(DishRecipe.objects.get(id=self.dish.id), client=fake)
        self.assertEqual(fake.remote_rows, [])
        self.assertEqual(sorted((m, item, Decimal(q), d) for _, m, item, q, _, d, _ in fake.deltas), [
            ('Potato', 'potato', Decimal(60), 'add'),
            ('Smoked Tenderloin', 'raw', Decimal(220), 'remove'),
            ('Smoked Tenderloin', 'smoked', Decimal(220), 'add')])

    def test_skips_a_dish_without_the_raw_steak(self):
        DishRecipeIngredient.objects.filter(id=self.raw.id).update(item_sku='OTHER')
        before = self._state()
        self.assertIn('skipped', self._run('--commit'))
        self.assertEqual(self._state(), before)

    def test_skips_options_edited_since(self):
        ModifierOptionIngredient.objects.filter(item_sku='B1711').update(quantity=180)
        before = self._state()
        self.assertIn('changed since', self._run('--commit'))
        self.assertEqual(self._state(), before)
