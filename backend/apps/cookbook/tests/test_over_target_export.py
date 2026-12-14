import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from openpyxl import load_workbook
from rest_framework.test import APIClient, APITestCase

from apps.cookbook.models import Branch, DishRecipe


class OverTargetExportTests(APITestCase):
    URL = '/api/cookbook/over-target/export/'

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(get_user_model().objects.create_superuser('chef', password='x'))
        self.luma, self.dine = (Branch.objects.create(name_en=n) for n in ('Luma', 'Dine'))
        self._dish('Steak', self.luma, '10.000', '6.000', lines=[
            {'sku': 'A', 'amount': '1.0000', 'status': 'ok'},
            {'sku': 'B', 'amount': '5.0000', 'status': 'ok'},
            {'sku': 'C', 'amount': '0.0000', 'status': 'no_price'}])
        self._dish('Soup', self.luma, '3.000', '0.900')     # exactly on target
        self._dish('Salad', self.dine, '2.000', '0.800')
        self._dish('No price', self.dine, None, '0.800')

    def _dish(self, name, branch, price, cost, lines=()):
        d = DishRecipe.objects.create(
            name_en=name, branch_ref=branch, selling_price=price and Decimal(price), cost=Decimal(cost))
        DishRecipe.objects.filter(pk=d.pk).update(cost_breakdown={'lines': list(lines)})

    def _rows(self, **params):
        resp = self.client.get(self.URL, params)
        self.assertEqual(resp.status_code, 200)
        wb = load_workbook(io.BytesIO(resp.content))
        head, *rows = wb['All'].iter_rows(values_only=True)
        return wb, [dict(zip(head, r)) for r in rows]

    def test_worst_first_with_the_price_that_reaches_the_target(self):
        wb, rows = self._rows()
        self.assertEqual([r['Dish'] for r in rows], ['Steak', 'Salad'])
        self.assertEqual(wb.sheetnames, ['All', 'Dine', 'Luma'])
        steak = rows[0]
        self.assertEqual((steak['Food cost %'], steak['Price for 30% (KWD)'], steak['Price change (KWD)']),
                         (60, 20, 10))
        self.assertEqual(steak['Or cut cost by (KWD) for 30%'], 3)
        self.assertEqual((steak['Ingredient 1'], steak['Share 1 %']), ('B', 83.3))
        self.assertEqual(steak['Lines with no cost'], 1)
        # 0.800 / 30% = 2.667 → the next 50 fils
        self.assertEqual(rows[1]['Price for 30% (KWD)'], 2.7)

    def test_one_branch(self):
        _, rows = self._rows(branch='Dine')
        self.assertEqual([r['Dish'] for r in rows], ['Salad'])

    def test_needs_costing_view(self):
        self.client.force_authenticate(get_user_model().objects.create_user('nobody', password='x'))
        self.assertEqual(self.client.get(self.URL).status_code, 403)
