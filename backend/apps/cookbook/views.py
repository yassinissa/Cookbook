from django.db.models import (
    BooleanField, Count, ExpressionWrapper, IntegerField, OuterRef, Q, Subquery, Value,
)
from django.db.models.functions import Coalesce
from rest_framework import viewsets, mixins
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import ScopedQuerySetMixin, capability_required

from .models import (
    MenuCategory, Branch, PrepKitchen, Section, Approver, Allergen, ServiceStyle, UnitScale,
    StandardMeasurementConversion, TasteDescriptor, DishRecipe, ProductionRecipe,
    DishPriceHistory, DishRecipeActivityLog, ProductionCostHistory,
    ProductionRecipeActivityLog, ActivityActionType,
    ItemConversion, ItemNutrition, ItemStorage, ActivityArea,
    DishRecipeIngredient, ProductionRecipeIngredient,
)
from .audit import AuditedViewSetMixin, record, object_state, num
from .serializers import (
    MenuCategorySerializer, BranchSerializer, SectionSerializer, ApproverSerializer,
    AllergenSerializer, ServiceStyleSerializer, UnitScaleSerializer,
    StandardMeasurementConversionSerializer, TasteDescriptorSerializer,
    DishRecipeListSerializer, DishRecipeDetailSerializer, DishRecipeWriteSerializer,
    ProductionRecipeListSerializer, ProductionRecipeDetailSerializer, ProductionRecipeWriteSerializer,
    ItemConversionSerializer, ItemNutritionSerializer, ItemStorageSerializer,
)
from .serializers.reference import PrepKitchenSerializer
from .services import apply_cost
from .publishing import RecipeNotReady, RecipePublishError, publish_dish_recipe, publish_production_recipe
from .versioning import diff_recipes, diff_summary


class ReadOnlyReferenceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Reference data is seeded/edited via Django admin, not this API."""
    permission_classes = [IsAuthenticated]
    pagination_class = None


class BrandListItemViewSet(AuditedViewSetMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin,
                           ReadOnlyReferenceViewSet):
    """Categories / sections: readable by anyone signed in; created and
    renamed from the Brands screen (admin.branches), which is where a brand's
    own lists are managed. No delete — dishes reference them."""
    permission_classes = [capability_required(default=None, by_action={
        'create': 'admin.branches', 'update': 'admin.branches', 'partial_update': 'admin.branches',
    })]
    audit_area = ActivityArea.ADMIN

    def audit_subject_fields(self, obj):
        return {'label': obj.name, 'label_ar': getattr(obj, 'name_ar', ''), 'path': '/admin/branches'}


class MenuCategoryViewSet(BrandListItemViewSet):
    queryset = MenuCategory.objects.prefetch_related('branches')
    serializer_class = MenuCategorySerializer
    audit_subject, audit_prefix = 'menu_category', 'category'


class BranchViewSet(
    AuditedViewSetMixin,
    mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Branch doubles as "brand" — the key every dish publish sends to
    inventory-platform (see Branch.slug / apps.cookbook.publishing). Unlike
    other reference data, this one earns an in-product create/edit screen
    (gated by admin.branches) rather than staying Django-admin-only: getting
    the brand key right is now load-bearing for POS matching correctness.
    No delete — branches are referenced too widely to remove safely."""
    queryset = Branch.objects.all()
    serializer_class = BranchSerializer
    pagination_class = None
    audit_area, audit_subject, audit_prefix = ActivityArea.ADMIN, 'branch', 'branch'

    def audit_subject_fields(self, obj):
        return {'label': obj.name_en, 'label_ar': obj.name_ar, 'code': obj.slug,
                'path': '/admin/branches', 'branch': obj}

    def audit_state(self, obj):
        return {**super().audit_state(obj),
                'categories': ', '.join(c.name for c in obj.menu_categories.order_by('sort_order', 'name')) or None,
                'sections': ', '.join(s.name for s in obj.sections.order_by('name')) or None}

    def get_queryset(self):
        return super().get_queryset().prefetch_related('menu_categories', 'sections')
    permission_classes = [capability_required(default=None, by_action={
        'create': 'admin.branches', 'update': 'admin.branches', 'partial_update': 'admin.branches',
    })]


class PrepKitchenViewSet(
    AuditedViewSetMixin,
    mixins.ListModelMixin, mixins.RetrieveModelMixin,
    mixins.CreateModelMixin, mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Mirrors BranchViewSet: PrepKitchen.inventory_store_id is the join key
    a production recipe needs to publish to inventory-platform (see
    apps.cookbook.publishing), so — unlike the rest of reference data, which
    stays Django-admin-only — this one earns an in-product create/edit
    screen, gated by admin.prep_kitchens. No delete — prep kitchens are
    referenced by production recipes too widely to remove safely."""
    queryset = PrepKitchen.objects.all()
    serializer_class = PrepKitchenSerializer
    pagination_class = None
    audit_area, audit_subject, audit_prefix = ActivityArea.ADMIN, 'prep_kitchen', 'kitchen'

    def audit_subject_fields(self, obj):
        return {'label': obj.name_en, 'label_ar': getattr(obj, 'name_ar', ''),
                'path': '/admin/prep-kitchens', 'prep_kitchen': obj}
    permission_classes = [capability_required(default=None, by_action={
        'create': 'admin.prep_kitchens', 'update': 'admin.prep_kitchens', 'partial_update': 'admin.prep_kitchens',
    })]


class SectionViewSet(BrandListItemViewSet):
    queryset = Section.objects.prefetch_related('branches')
    serializer_class = SectionSerializer
    audit_subject, audit_prefix = 'section', 'station'


class ApproverViewSet(ReadOnlyReferenceViewSet):
    queryset = Approver.objects.all()
    serializer_class = ApproverSerializer


class AllergenViewSet(ReadOnlyReferenceViewSet):
    queryset = Allergen.objects.all()
    serializer_class = AllergenSerializer


class ServiceStyleViewSet(ReadOnlyReferenceViewSet):
    queryset = ServiceStyle.objects.all()
    serializer_class = ServiceStyleSerializer


class UnitScaleViewSet(ReadOnlyReferenceViewSet):
    queryset = UnitScale.objects.all()
    serializer_class = UnitScaleSerializer


class StandardMeasurementConversionViewSet(ReadOnlyReferenceViewSet):
    queryset = StandardMeasurementConversion.objects.all()
    serializer_class = StandardMeasurementConversionSerializer


class TasteDescriptorViewSet(ReadOnlyReferenceViewSet):
    queryset = TasteDescriptor.objects.all()
    serializer_class = TasteDescriptorSerializer


class RecipeViewSetBase(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet,
):
    """
    Shared create/update/recalculate behavior for both recipe types: the
    write serializer stashes _unknown_skus (item_sku not found in
    inventory-platform) on the instance, surfaced here as a response
    warning rather than a hard failure — the recipe still saves.
    """
    permission_classes = [IsAuthenticated]
    detail_serializer_class = None  # set by subclass
    list_related = ()               # FKs the list row reads; set by subclass
    # The list is paged (25) and the app fetches every page in parallel: with
    # no ORDER BY, Postgres may hand back overlapping pages, so some recipes
    # showed twice and others never (Luma's drinks, 2026-12-02). `id` breaks
    # name ties. OrderingFilter uses this when the request sends no ordering.
    ordering = ['name_en', 'id']

    def get_queryset(self):
        """The list shows only current versions; archived revisions stay
        retrievable by id (?all_versions=1 also lists them)."""
        qs = super().get_queryset()
        if self.action == 'list':
            if self.request.query_params.get('all_versions') != '1':
                qs = qs.filter(is_current=True)
            line_model = qs.model._meta.get_field('ingredients').related_model
            lines = (line_model.objects.filter(recipe=OuterRef('pk')).order_by()
                     .values('recipe').annotate(n=Count('pk')).values('n'))
            # A row needs none of the recipe's lines, steps or logs: loading
            # them for every dish made this list take ~18s (2026-12-14).
            # Clearing prefetches here keeps detail/edit untouched.
            qs = (qs.prefetch_related(None)
                  .select_related(None).select_related(*self.list_related)
                  .defer('cost_breakdown', 'nutrition', 'notes')
                  .annotate(
                      _ingredient_count=Coalesce(Subquery(lines), Value(0), output_field=IntegerField()),
                      _has_uncosted_lines=ExpressionWrapper(
                          Q(cost_breakdown__issues__0__isnull=False), output_field=BooleanField()),
                  ))
        return qs

    def _response_with_warnings(self, instance, status_code=200):
        detail = self.detail_serializer_class(instance).data
        warnings = [f'Unknown item SKU (not costed): {s}' for s in getattr(instance, '_unknown_skus', [])]
        for issue in getattr(instance, '_cost_issues', []):
            if issue['status'] != 'unknown_sku':
                warnings.append(f"{issue['sku']}: {issue['detail'] or issue['status']}")
        if warnings:
            detail['_warnings'] = warnings
        return Response(detail, status=status_code)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return self._response_with_warnings(instance, status_code=201)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()
        return self._response_with_warnings(instance)

    def _snapshot_and_log_recalculate(self, recipe, request):
        """Override per recipe type: write a history row + activity log entry."""
        raise NotImplementedError

    audit_area = None  # set by subclass

    def perform_destroy(self, instance):
        # The recipe's own log cascades away with it, so the delete is
        # recorded on the system log, which outlives it.
        dish = self.audit_area == ActivityArea.DISH
        record(
            self.request, area=self.audit_area, action=ActivityActionType.DELETED,
            subject_type='dish_recipe' if dish else 'production_recipe',
            subject_id=instance.pk, label=instance.name_en, label_ar=instance.name_ar,
            code=instance.recipe_code, description=f'Deleted at version {instance.version}',
            branch=instance.branch_ref if dish else None,
            prep_kitchen=None if dish else instance.prep_kitchen_ref,
        )
        super().perform_destroy(instance)

    @action(detail=True, methods=['post'])
    def recalculate(self, request, pk=None):
        """Recompute cost from current item prices + conversions and persist."""
        recipe = self.get_object()
        old = {'cost': recipe.cost, 'labor_cost': recipe.labor_cost}
        apply_cost(recipe)
        recipe.save(update_fields=['cost', 'labor_cost', 'cost_breakdown', 'nutrition'])
        # an adjustment, never a version: the recipe is the same, its cost moved
        recipe._recalc_changes = {'fields': [
            {'field': f, 'from': str(old[f]), 'to': str(getattr(recipe, f))}
            for f in old if old[f] != getattr(recipe, f)
        ]}
        self._snapshot_and_log_recalculate(recipe, request)
        return self._response_with_warnings(recipe)

    # ── publish to inventory-platform ────────────────────────────────────
    def _publish_to_inventory(self, recipe):
        """Override per recipe type: call the right publishing.* function,
        return its {inventory_recipe_id, published_at, warnings} dict."""
        raise NotImplementedError

    def _log_published(self, recipe, request):
        """Override per recipe type: write an activity-log entry."""
        raise NotImplementedError

    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        """Push this recipe to inventory-platform (POST first time, PATCH
        after). Ingredient/unit mismatches come back as `warnings`, not
        failures. A recipe that needs fixing first (no branch, a unit that
        can't convert, ...) is a 400; a failure on the platform's side is a
        502 with its message."""
        recipe = self.get_object()
        try:
            result = self._publish_to_inventory(recipe)
        except RecipeNotReady as e:
            return Response({'detail': str(e)}, status=400)
        except RecipePublishError as e:
            return Response({'detail': str(e)}, status=502)
        self._log_published(recipe, request)
        detail = self.detail_serializer_class(recipe).data
        detail['_publish'] = result
        return Response(detail)

    # ── version history ──────────────────────────────────────────────────
    def _lineage(self, recipe):
        """Every version row for this recipe, oldest first. Archived rows are
        reachable here because get_queryset() only hides them for `list`."""
        model = type(recipe)
        return list(
            model.objects
            .filter(lineage_key=recipe.lineage_key)
            .prefetch_related('ingredients__unit', 'steps')
            .order_by('version', 'created_at')
        )

    @action(detail=True, methods=['get'])
    def versions(self, request, pk=None):
        recipe = self.get_object()
        rows = self._lineage(recipe)
        # who made each version, and when — the change log sits on the live row
        live = next((r for r in rows if r.is_current), recipe)
        made = {l.version: l for l in live.activity_log.filter(is_new_version=True).order_by('-created_at')}
        out = []
        for i, row in enumerate(rows):
            entry = {
                'id': str(row.id),
                'version': row.version,
                'is_current': row.is_current,
                'is_viewed': str(row.id) == str(recipe.id),
                'revision': row.revision,
                'revision_date': row.revision_date,
                'cost': str(row.cost),
                'selling_price': str(row.selling_price) if getattr(row, 'selling_price', None) is not None else None,
                'output_qty': str(row.output_qty) if getattr(row, 'output_qty', None) is not None else None,
                'created_at': row.created_at,
                'updated_at': row.updated_at,
                'changed_by': made[row.version].changed_by if row.version in made else None,
                'changed_at': made[row.version].created_at if row.version in made else None,
                'changes_from_previous': diff_summary(rows[i - 1], row) if i else None,
            }
            out.append(entry)
        return Response({'lineage_key': str(recipe.lineage_key), 'versions': out})

    @action(detail=True, methods=['get'])
    def diff(self, request, pk=None):
        recipe = self.get_object()
        rows = {str(r.id): r for r in self._lineage(recipe)}
        if len(rows) < 2:
            raise ValidationError('This recipe has only one version.')

        ordered = sorted(rows.values(), key=lambda r: (r.version, r.created_at))
        b_id = request.query_params.get('b') or str(ordered[-1].id)
        a_id = request.query_params.get('a') or (
            str(ordered[ordered.index(rows[b_id]) - 1].id) if b_id in rows and ordered.index(rows[b_id]) > 0
            else str(ordered[0].id)
        )
        if a_id not in rows or b_id not in rows:
            raise NotFound('Both versions must belong to this recipe.')

        a, b = rows[a_id], rows[b_id]
        older, newer = sorted((a, b), key=lambda r: (r.version, r.created_at))
        return Response({
            'from': {'id': str(older.id), 'version': older.version},
            'to': {'id': str(newer.id), 'version': newer.version},
            **diff_recipes(older, newer),
        })


class DishRecipeViewSet(ScopedQuerySetMixin, RecipeViewSetBase):
    scope_kind = 'branch'
    scope_field = 'branch_ref_id'
    permission_classes = [capability_required(default='dish.view', by_action={
        'list': 'dish.view', 'retrieve': 'dish.view',
        'create': 'dish.edit', 'update': 'dish.edit', 'partial_update': 'dish.edit',
        'destroy': 'dish.delete',
        'recalculate': 'costing.recalculate',
        'versions': 'recipe.history', 'diff': 'recipe.history',
        'publish': 'recipe.publish',
    })]
    queryset = DishRecipe.objects.select_related(
        'category', 'section', 'service_style', 'approved_by', 'qa_approved_by', 'branch_ref',
    ).prefetch_related('ingredients__unit', 'steps', 'allergens', 'standard', 'price_history', 'activity_log')
    detail_serializer_class = DishRecipeDetailSerializer
    list_related = ('category', 'section', 'branch_ref', 'standard')
    audit_area = ActivityArea.DISH

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return DishRecipeWriteSerializer
        if self.action == 'retrieve':
            return DishRecipeDetailSerializer
        return DishRecipeListSerializer

    def _snapshot_and_log_recalculate(self, recipe, request):
        DishPriceHistory.objects.create(dish_recipe=recipe, cost=recipe.cost, selling_price=recipe.selling_price)
        DishRecipeActivityLog.objects.create(
            recipe=recipe, action_type=ActivityActionType.RECALCULATED, changed_by=request.user.username,
            changes=recipe._recalc_changes, version=recipe.version,
        )

    def _publish_to_inventory(self, recipe):
        return publish_dish_recipe(recipe)

    def _log_published(self, recipe, request):
        DishRecipeActivityLog.objects.create(
            recipe=recipe, action_type=ActivityActionType.PUBLISHED, changed_by=request.user.username,
            description=f'Pushed to inventory-platform (#{recipe.inventory_recipe_id})',
            version=recipe.version,
        )


class ProductionRecipeViewSet(ScopedQuerySetMixin, RecipeViewSetBase):
    scope_kind = 'prep_kitchen'
    scope_field = 'prep_kitchen_ref_id'
    permission_classes = [capability_required(default='production.view', by_action={
        'list': 'production.view', 'retrieve': 'production.view',
        'create': 'production.edit', 'update': 'production.edit', 'partial_update': 'production.edit',
        'destroy': 'production.delete',
        'recalculate': 'costing.recalculate',
        'versions': 'recipe.history', 'diff': 'recipe.history',
        'publish': 'recipe.publish',
    })]
    queryset = ProductionRecipe.objects.select_related(
        'section', 'approved_by', 'qa_approved_by', 'output_unit', 'prep_kitchen_ref',
    ).prefetch_related('ingredients__unit', 'steps', 'cost_history', 'activity_log')
    detail_serializer_class = ProductionRecipeDetailSerializer
    list_related = ('section', 'prep_kitchen_ref', 'branch_ref', 'output_unit')
    audit_area = ActivityArea.PRODUCTION

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return ProductionRecipeWriteSerializer
        if self.action == 'retrieve':
            return ProductionRecipeDetailSerializer
        return ProductionRecipeListSerializer

    def _snapshot_and_log_recalculate(self, recipe, request):
        ProductionCostHistory.objects.create(production_recipe=recipe, cost=recipe.cost, output_qty=recipe.output_qty)
        ProductionRecipeActivityLog.objects.create(
            recipe=recipe, action_type=ActivityActionType.RECALCULATED, changed_by=request.user.username,
            changes=recipe._recalc_changes, version=recipe.version,
        )

    def _publish_to_inventory(self, recipe):
        return publish_production_recipe(recipe)

    def _log_published(self, recipe, request):
        ProductionRecipeActivityLog.objects.create(
            recipe=recipe, action_type=ActivityActionType.PUBLISHED, changed_by=request.user.username,
            description=f'Pushed to inventory-platform (#{recipe.inventory_recipe_id})',
            version=recipe.version,
        )


class ItemSupplementAudit(AuditedViewSetMixin):
    """Audit for the per-SKU supplements: the subject is the inventory item.
    Its name isn't stored here, so it's borrowed from any recipe line that
    snapshots it (no network call on a save); the SKU is the fallback."""
    audit_area = ActivityArea.ITEM

    def audit_subject_fields(self, obj):
        sku = obj.item_sku
        name = next((
            n for model in (DishRecipeIngredient, ProductionRecipeIngredient)
            for n in model.objects.filter(item_sku=sku).exclude(item_name_snapshot='')
            .values_list('item_name_snapshot', flat=True)[:1]
        ), None)
        return {'label': name or sku, 'code': sku, 'path': f'/inventory?q={sku}'}

    def audit_state(self, obj):
        return object_state(obj, skip=('item_sku',) + tuple(self.audit_skip))


class ItemConversionViewSet(
    ItemSupplementAudit,
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet,
):
    """Looked up by item_sku directly (unique on the model) rather than a
    UUID — GET/PATCH/DELETE /api/cookbook/item-conversions/<SKU>/."""
    permission_classes = [IsAuthenticated]
    queryset = ItemConversion.objects.prefetch_related('lines__unit').select_related('updated_by', 'approved_by')
    serializer_class = ItemConversionSerializer
    lookup_field = 'item_sku'
    lookup_value_regex = '[^/]+'
    audit_subject, audit_prefix = 'item_conversion', 'conversion'
    audit_skip = ('cost_updated_at',)

    def audit_state(self, obj):
        state = super().audit_state(obj)
        for line in obj.lines.select_related('unit').all():
            value = f'{num(line.quantity)} {line.unit.code}'
            if line.gram_equivalent is not None:
                value += f' (= {num(line.gram_equivalent)} g)'
            state[f'line {line.label}'] = value
        return state

    # Every change is pushed to inventory-platform straight away, so POS
    # deductions there use the new numbers without re-publishing recipes.
    # The save never fails on it: the outcome rides along as
    # `inventory_sync`, and the next publish syncs again.
    def _sync(self, sku):
        from apps.integrations.inventory_client import InventoryAPIError
        from .publishing import sync_item_conversions
        try:
            r = sync_item_conversions([sku])
        except InventoryAPIError as e:
            return {'ok': False, 'error': str(e)[:300]}
        return {'ok': True, 'problems': r['problems'], 'skipped': r['skipped']}

    def create(self, request, *args, **kwargs):
        resp = super().create(request, *args, **kwargs)
        resp.data['inventory_sync'] = self._sync(resp.data['item_sku'])
        return resp

    def update(self, request, *args, **kwargs):
        resp = super().update(request, *args, **kwargs)
        resp.data['inventory_sync'] = self._sync(resp.data['item_sku'])
        return resp

    def perform_destroy(self, instance):
        sku = instance.item_sku
        super().perform_destroy(instance)
        self._sync(sku)


class ItemNutritionViewSet(
    ItemSupplementAudit,
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet,
):
    """Looked up by item_sku directly — GET/PATCH/DELETE /api/cookbook/item-nutrition/<SKU>/."""
    permission_classes = [IsAuthenticated]
    queryset = ItemNutrition.objects.select_related('unit_scale', 'updated_by', 'approved_by')
    serializer_class = ItemNutritionSerializer
    lookup_field = 'item_sku'
    lookup_value_regex = '[^/]+'
    audit_subject, audit_prefix = 'item_nutrition', 'nutrition'


class ItemStorageViewSet(
    ItemSupplementAudit,
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet,
):
    """Looked up by item_sku directly — GET/PATCH/DELETE /api/cookbook/item-storage/<SKU>/."""
    permission_classes = [IsAuthenticated]
    queryset = ItemStorage.objects.select_related('updated_by', 'approved_by')
    serializer_class = ItemStorageSerializer
    lookup_field = 'item_sku'
    lookup_value_regex = '[^/]+'
    audit_subject, audit_prefix = 'item_storage', 'storage'
