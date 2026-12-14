"""The dish / production lists are paged (25) and the app fetches every page in
parallel, so each page must come from one fixed order: unordered, Postgres may
return overlapping pages and recipes go missing from the screen (Luma's
drinks, 2026-12-02)."""
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from apps.cookbook.models import (
    Branch, DishRecipe, DishRecipeIngredient, DishStandard, ProductionRecipe, UnitScale,
)

User = get_user_model()


class RecipeListPagingTests(APITestCase):
    def setUp(self):
        luma = Branch.objects.create(name_en='Luma P')
        # same names twice (two brands can carry one) so `id` must break the tie
        for i in range(30):
            DishRecipe.objects.create(name_en=f'Drink {i % 15:02d}', recipe_code=f'P{i}', branch_ref=luma)
        self.client = APIClient(HTTP_ACCEPT='application/json')
        self.client.force_authenticate(User.objects.create_superuser('boss', password='x'))

    def test_list_has_a_stable_total_order(self):
        rows = []
        for page in (1, 2):
            rows += self.client.get('/api/cookbook/dish-recipes/', {'page': page}).data['results']
        keys = [(r['name_en'], str(r['id'])) for r in rows]
        self.assertEqual(len(keys), 30)
        self.assertEqual(len(set(keys)), 30)                    # nothing twice, nothing missing
        self.assertEqual([k[0] for k in keys], sorted(k[0] for k in keys))

    def test_the_queryset_is_ordered(self):
        from apps.cookbook.views import DishRecipeViewSet, ProductionRecipeViewSet
        for view in (DishRecipeViewSet, ProductionRecipeViewSet):
            self.assertEqual(view.ordering, ['name_en', 'id'])

    def test_page_size_lets_a_screen_load_the_whole_list_in_one_call(self):
        for path in ('dish-recipes', 'dish-standards', 'plating-guides'):
            data = self.client.get(f'/api/cookbook/{path}/', {'page_size': 500}).data
            self.assertEqual((len(data['results']), data['next']), (30, None), path)
        # and stays 25 for anyone who doesn't ask
        self.assertEqual(len(self.client.get('/api/cookbook/dish-recipes/').data['results']), 25)

    def test_list_query_count_does_not_grow_with_rows(self):
        first = DishRecipe.objects.order_by('name_en', 'id').first()
        gram, _ = UnitScale.objects.get_or_create(code='g', defaults={'description': 'Gram'})
        for sku in ('A', 'B'):
            DishRecipeIngredient.objects.create(recipe=first, item_sku=sku, quantity=1, unit=gram)
        DishRecipe.objects.filter(pk=first.pk).update(
            cost_breakdown={'issues': [{'sku': 'A', 'status': 'no_price'}]})
        DishStandard.objects.create(dish_recipe=first)
        for i in range(5):
            ProductionRecipe.objects.create(name_en=f'Batch {i}', output_qty=1, output_unit=gram)
        for path in ('dish-recipes', 'production-recipes'):
            with self.assertNumQueries(2):          # count + one page, no per-row or prefetch queries
                data = self.client.get(f'/api/cookbook/{path}/', {'page_size': 500}).data
            if path == 'dish-recipes':
                rows = {str(r['id']): r for r in data['results']}
                row = rows.pop(str(first.pk))
                self.assertEqual((row['ingredient_count'], row['has_standard'], row['has_uncosted_lines']),
                                 (2, True, True))
                self.assertTrue(all(r['ingredient_count'] == 0 and not r['has_uncosted_lines'] for r in rows.values()))
