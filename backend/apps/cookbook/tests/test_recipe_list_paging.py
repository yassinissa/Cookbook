"""The dish / production lists are paged (25) and the app fetches every page in
parallel, so each page must come from one fixed order: unordered, Postgres may
return overlapping pages and recipes go missing from the screen (Luma's
drinks, 2026-12-02)."""
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from apps.cookbook.models import Branch, DishRecipe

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
