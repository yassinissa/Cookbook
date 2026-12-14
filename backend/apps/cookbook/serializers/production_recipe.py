from django.utils import timezone
from rest_framework import serializers

from apps.accounts.access import ALL, access_for
from apps.cookbook.models import (
    PrepKitchen, ProductionRecipe, ProductionRecipeIngredient, ProductionRecipeStep,
    ProductionCostHistory, ProductionRecipeActivityLog, ActivityActionType,
)
from apps.cookbook.services import apply_cost
from apps.cookbook.versioning import (
    EMPTY_STATE, archive_current_version, diff_states, edit_is_a_new_version, has_changes,
    recipe_state, version_code,
)
from .reference import SectionSerializer, ApproverSerializer, UnitScaleSerializer
from .mixins import HidesCostingFields
from .ingredient_lines import clean_ingredient_lines


class ProductionRecipeIngredientSerializer(serializers.ModelSerializer):
    unit_detail = UnitScaleSerializer(source='unit', read_only=True)

    class Meta:
        model  = ProductionRecipeIngredient
        fields = ['id', 'order', 'item_sku', 'item_name_snapshot', 'prep_note', 'quantity', 'unit', 'unit_detail',
                  'alt_item_sku', 'alt_item_name_snapshot']


class ProductionRecipeStepSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ProductionRecipeStep
        fields = ['id', 'step_number', 'instruction']


class ProductionCostHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model  = ProductionCostHistory
        fields = ['id', 'cost', 'output_qty', 'created_at']


class ProductionRecipeActivityLogSerializer(serializers.ModelSerializer):
    action_type_display = serializers.CharField(source='get_action_type_display', read_only=True)

    class Meta:
        model  = ProductionRecipeActivityLog
        fields = ['id', 'action_type', 'action_type_display', 'description', 'changed_by', 'created_at']


class ProductionRecipeListSerializer(HidesCostingFields, serializers.ModelSerializer):
    section_name = serializers.CharField(source='section.name', read_only=True, default=None)
    prep_kitchen_name = serializers.CharField(source='prep_kitchen_ref.name_en', read_only=True, default=None)
    branch_name = serializers.CharField(source='branch_ref.name_en', read_only=True, default=None)
    output_unit_code = serializers.CharField(source='output_unit.code', read_only=True, default=None)
    ingredient_count = serializers.SerializerMethodField()
    is_published = serializers.SerializerMethodField()

    class Meta:
        model  = ProductionRecipe
        fields = [
            'id', 'name_en', 'name_ar', 'recipe_code', 'prep_kitchen', 'prep_kitchen_ref',
            'prep_kitchen_name', 'kind', 'branch_ref', 'branch_name', 'section', 'section_name',
            'output_item_sku', 'output_qty', 'output_unit', 'output_unit_code',
            'cost', 'version', 'is_current', 'is_published', 'ingredient_count', 'created_at',
        ]

    def get_ingredient_count(self, obj):
        # annotated by the list view; counted for a single instance
        annotated = getattr(obj, '_ingredient_count', None)
        return obj.ingredients.count() if annotated is None else annotated

    def get_is_published(self, obj):
        return bool(obj.inventory_recipe_id)


class ProductionRecipeDetailSerializer(HidesCostingFields, serializers.ModelSerializer):
    section       = SectionSerializer(read_only=True)
    approved_by   = ApproverSerializer(read_only=True)
    qa_approved_by = ApproverSerializer(read_only=True)
    output_unit   = UnitScaleSerializer(read_only=True)
    ingredients   = ProductionRecipeIngredientSerializer(many=True, read_only=True)
    steps         = ProductionRecipeStepSerializer(many=True, read_only=True)
    cost_per_unit = serializers.SerializerMethodField()
    cost_history  = ProductionCostHistorySerializer(many=True, read_only=True)
    activity_log  = ProductionRecipeActivityLogSerializer(many=True, read_only=True)
    publish_stale = serializers.SerializerMethodField()

    class Meta:
        model  = ProductionRecipe
        fields = [
            'id', 'name_en', 'name_ar', 'recipe_code', 'revision', 'revision_date',
            'prep_kitchen', 'prep_kitchen_ref', 'kind', 'branch_ref', 'section',
            'output_item_sku', 'output_qty', 'output_unit',
            'prep_time_minutes', 'expected_waste_pct', 'include_labor_cost',
            'labor_cost', 'cost', 'cost_breakdown', 'nutrition', 'cost_per_unit',
            'approved_by', 'qa_approved_by', 'approved_at', 'notes',
            'version', 'is_current', 'ingredients', 'steps',
            'cost_history', 'activity_log',
            'inventory_recipe_id', 'published_at', 'publish_error', 'publish_stale',
            'created_at', 'updated_at',
        ]

    def get_publish_stale(self, obj):
        # a > 1s gap is a real edit; sub-second is just the publish save itself
        if obj.published_at is None:
            return False
        return (obj.updated_at - obj.published_at).total_seconds() > 1

    def get_cost_per_unit(self, obj):
        if obj.output_qty and obj.output_qty > 0:
            return round(obj.cost / obj.output_qty, 3)
        return None


class ProductionRecipeWriteSerializer(serializers.ModelSerializer):
    ingredients = serializers.ListField(child=serializers.DictField(), write_only=True, required=False)
    steps       = serializers.ListField(child=serializers.DictField(), write_only=True, required=False)

    class Meta:
        model  = ProductionRecipe
        fields = [
            'name_en', 'name_ar', 'recipe_code', 'revision', 'revision_date',
            'prep_kitchen', 'prep_kitchen_ref', 'kind', 'branch_ref', 'section',
            'output_item_sku', 'output_qty', 'output_unit',
            'prep_time_minutes', 'expected_waste_pct', 'include_labor_cost',
            'approved_by', 'qa_approved_by', 'approved_at', 'notes',
            'ingredients', 'steps',
        ]
        # labor_cost is recomputed on save, not accepted from the client

    def validate(self, attrs):
        if 'ingredients' in attrs:
            attrs['ingredients'] = clean_ingredient_lines(attrs['ingredients'])
        # Branch prep: made by a brand's restaurants, not a prep kitchen. It
        # needs the brand and never carries a prep kitchen (so prep cooks,
        # who are scoped by prep kitchen, never see it).
        kind = attrs.get('kind', getattr(self.instance, 'kind', ProductionRecipe.KIND_PREP_KITCHEN))
        if kind == ProductionRecipe.KIND_BRANCH_PREP:
            brand = attrs.get('branch_ref', getattr(self.instance, 'branch_ref', None))
            if brand is None:
                raise serializers.ValidationError(
                    {'branch_ref': 'Choose the brand whose restaurants make this.'})
            attrs['prep_kitchen_ref'] = None
            attrs['prep_kitchen'] = ''
        elif 'kind' in attrs:
            attrs['branch_ref'] = None
        request = self.context.get('request')
        if not request:
            return attrs
        access = access_for(request)
        scope = access.scope.prep_kitchen_ids
        if access.is_superuser or scope is ALL:
            return attrs

        chosen = attrs.get('prep_kitchen_ref')
        if chosen is None and self.instance is None and len(scope) == 1:
            chosen = PrepKitchen.objects.filter(id=next(iter(scope))).first()
            attrs['prep_kitchen_ref'] = chosen
        effective = chosen or getattr(self.instance, 'prep_kitchen_ref', None)
        if effective is None or str(effective.id) not in scope:
            raise serializers.ValidationError(
                {'prep_kitchen_ref': 'This recipe must belong to a prep kitchen you are assigned to.'})
        return attrs

    def _save_ingredients(self, recipe, ingredient_data):
        for i, ing in enumerate(ingredient_data):
            ProductionRecipeIngredient.objects.create(
                recipe=recipe,
                order=ing.get('order', i),
                item_sku=ing['item_sku'],
                item_name_snapshot=ing.get('item_name_snapshot', ''),
                prep_note=ing.get('prep_note', ''),
                quantity=ing['quantity'],
                unit_id=ing['unit'],
                alt_item_sku=ing.get('alt_item_sku', ''),
                alt_item_name_snapshot=ing.get('alt_item_name_snapshot', ''),
            )

    def _save_steps(self, recipe, step_data):
        for i, s in enumerate(step_data):
            ProductionRecipeStep.objects.create(
                recipe=recipe,
                step_number=s.get('step_number', i + 1),
                instruction=s['instruction'],
            )

    def _changed_by(self):
        request = self.context.get('request')
        return getattr(getattr(request, 'user', None), 'username', '') if request else ''

    def _snapshot_cost(self, recipe):
        ProductionCostHistory.objects.create(production_recipe=recipe, cost=recipe.cost, output_qty=recipe.output_qty)

    def _log(self, recipe, action_type, description='', changes=None, is_new_version=False):
        ProductionRecipeActivityLog.objects.create(
            recipe=recipe, action_type=action_type, description=description, changed_by=self._changed_by(),
            changes=changes or {}, version=recipe.version, is_new_version=is_new_version,
        )

    def create(self, validated_data):
        ingredient_data = validated_data.pop('ingredients', [])
        step_data       = validated_data.pop('steps', [])

        # the version code is the system's to assign, never the client's
        validated_data.pop('revision_date', None)
        validated_data['revision'] = version_code(1)
        recipe = ProductionRecipe(revision_date=timezone.localdate(), **validated_data)
        apply_cost(recipe, ingredient_data)
        recipe.save()
        self._save_ingredients(recipe, ingredient_data)
        self._save_steps(recipe, step_data)
        self._snapshot_cost(recipe)
        self._log(recipe, ActivityActionType.CREATED, is_new_version=True,
                  changes=diff_states(EMPTY_STATE, recipe_state(recipe)))
        return recipe

    def update(self, instance, validated_data):
        ingredient_data = validated_data.pop('ingredients', None)
        step_data       = validated_data.pop('steps', None)

        old_cost, old_qty = instance.cost, instance.output_qty
        before = recipe_state(instance)

        versioned = edit_is_a_new_version(instance, validated_data, ingredient_data, step_data)
        validated_data.pop('revision', None)
        validated_data.pop('revision_date', None)
        if versioned:
            archive_current_version(instance)
            instance.version = (instance.version or 1) + 1
            instance.revision = version_code(instance.version)
            instance.revision_date = timezone.localdate()

        for attr, val in validated_data.items():
            setattr(instance, attr, val)

        if ingredient_data is not None:
            instance.ingredients.all().delete()
            self._save_ingredients(instance, ingredient_data)

        if step_data is not None:
            instance.steps.all().delete()
            self._save_steps(instance, step_data)

        apply_cost(instance, ingredient_data if ingredient_data is not None
                             else list(instance.ingredients.all()))
        instance.save()

        if instance.cost != old_cost or instance.output_qty != old_qty:
            self._snapshot_cost(instance)

        # the view's prefetch predates this save — drop it so the response
        # (and the change record) read the lines as they are now
        instance._prefetched_objects_cache = {}
        changes = diff_states(before, recipe_state(instance))
        # a save that changed nothing leaves no entry in the change log
        if versioned or has_changes(changes):
            self._log(instance, ActivityActionType.UPDATED,
                      f'Revised to v{instance.version}' if versioned else '',
                      changes=changes, is_new_version=versioned)
        return instance
