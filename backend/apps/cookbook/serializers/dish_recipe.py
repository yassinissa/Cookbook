import base64
import binascii
import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.access import ALL, access_for
from apps.cookbook.models import (
    Branch, DishRecipe, DishRecipeIngredient, DishRecipeStep, DishStandard,
    MenuCategory, Section, ServiceStyle, Approver, Allergen, UnitScale,
    DishPriceHistory, DishRecipeActivityLog, ActivityActionType,
)
from apps.cookbook.models.reference import brand_options
from apps.cookbook.services import apply_cost
from apps.cookbook.nutrition import allergen_rollup
from apps.cookbook.versioning import (
    EMPTY_STATE, archive_current_version, diff_states, edit_is_a_new_version, has_changes,
    model_values, recipe_state, side_record_changes, version_code,
)
from .reference import (
    MenuCategorySerializer, SectionSerializer, ServiceStyleSerializer,
    ApproverSerializer, AllergenSerializer, UnitScaleSerializer,
)
from .mixins import HidesCostingFields
from .ingredient_lines import clean_ingredient_lines


_IMAGE_EXT = {'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/png': 'png',
              'image/webp': 'webp', 'image/gif': 'gif'}
_IMAGE_FORMATS = {'JPEG', 'PNG', 'WEBP', 'GIF'}
_MAX_IMAGE_BYTES = 5 * 1024 * 1024
_MAX_IMAGE_PIXELS = 40_000_000   # ~40 MP — generous for a phone photo, stops decompression bombs


def verify_image_bytes(blob, *, field='image_data'):
    """The client declares the MIME type — don't trust it. Actually decode the
    bytes with Pillow so a script / HTML blob relabelled as image/png is
    rejected, and cap the pixel count so a tiny file can't expand to gigabytes
    of memory when it's later opened."""
    err = serializers.ValidationError(
        {field: 'Unsupported or corrupt image. Use JPEG, PNG, WebP or GIF.'})
    try:
        Image.open(BytesIO(blob)).verify()          # structural integrity check
        img = Image.open(BytesIO(blob))             # verify() leaves it unusable — reopen
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise err
    if (img.format or '').upper() not in _IMAGE_FORMATS:
        raise err
    w, h = img.size
    if w * h > _MAX_IMAGE_PIXELS:
        raise serializers.ValidationError({field: 'Image resolution is too large (max ~40 MP).'})


def _absolute_image_url(request, url):
    """Uploaded photos are stored as a relative `/media/...` path; make it
    absolute so it resolves from a phone / another host, not just the API box."""
    if url and url.startswith('/') and request is not None:
        return request.build_absolute_uri(url)
    return url or ''


def apply_image_data(recipe, image_data):
    """`image_data` from the client is either '' (remove the photo) or a
    `data:<mime>;base64,<payload>` URI (a newly picked file). A plain http(s)
    URL still goes through the writable `image_url` field instead."""
    if image_data is None:
        return
    if image_data == '':
        recipe.image = None
        recipe.image_url = ''
        return
    if not image_data.startswith('data:'):
        raise serializers.ValidationError(
            {'image_data': 'Expected a data: URI or an empty string.'})
    try:
        header, payload = image_data.split(',', 1)
        mime = header.split(';')[0][5:].lower()
        ext = _IMAGE_EXT[mime]
        blob = base64.b64decode(payload, validate=True)
    except (ValueError, KeyError, binascii.Error):
        raise serializers.ValidationError(
            {'image_data': 'Unsupported or corrupt image. Use JPEG, PNG, WebP or GIF.'})
    if len(blob) > _MAX_IMAGE_BYTES:
        raise serializers.ValidationError({'image_data': 'Image must be 5 MB or smaller.'})
    verify_image_bytes(blob, field='image_data')
    recipe.image.save(f'{uuid.uuid4().hex}.{ext}', ContentFile(blob), save=False)
    recipe.image_url = recipe.image.url


class DishRecipeIngredientSerializer(serializers.ModelSerializer):
    unit_detail = UnitScaleSerializer(source='unit', read_only=True)

    class Meta:
        model  = DishRecipeIngredient
        fields = ['id', 'order', 'item_sku', 'item_name_snapshot', 'prep_note', 'quantity', 'unit', 'unit_detail',
                  'alt_item_sku', 'alt_item_name_snapshot']


class DishRecipeStepSerializer(serializers.ModelSerializer):
    class Meta:
        model  = DishRecipeStep
        fields = ['id', 'step_number', 'instruction']


class DishStandardSerializer(serializers.ModelSerializer):
    class Meta:
        model  = DishStandard
        exclude = ['dish_recipe']


class DishPriceHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model  = DishPriceHistory
        fields = ['id', 'cost', 'selling_price', 'created_at']


class DishRecipeActivityLogSerializer(serializers.ModelSerializer):
    action_type_display = serializers.CharField(source='get_action_type_display', read_only=True)

    class Meta:
        model  = DishRecipeActivityLog
        fields = ['id', 'action_type', 'action_type_display', 'description', 'changed_by', 'created_at']


class DishRecipeListSerializer(HidesCostingFields, serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True, default=None)
    section_name  = serializers.CharField(source='section.name', read_only=True, default=None)
    ingredient_count = serializers.SerializerMethodField()
    has_uncosted_lines = serializers.SerializerMethodField()
    has_standard = serializers.SerializerMethodField()
    is_published = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    branch_name = serializers.SerializerMethodField()

    class Meta:
        model  = DishRecipe
        fields = [
            'id', 'name_en', 'name_ar', 'recipe_code', 'branch_ref', 'branch_name',
            'category', 'category_name', 'section', 'section_name', 'pos_item_name',
            'selling_price', 'cost', 'image_url', 'rating', 'rating_status', 'has_standard',
            'is_published', 'version', 'is_current', 'ingredient_count', 'has_uncosted_lines',
            'created_at',
        ]

    def get_branch_name(self, obj):
        return obj.branch_ref.name_en if obj.branch_ref_id else ''

    def get_ingredient_count(self, obj):
        # annotated by the list view; counted for a single instance
        annotated = getattr(obj, '_ingredient_count', None)
        return obj.ingredients.count() if annotated is None else annotated

    def get_has_uncosted_lines(self, obj):
        annotated = getattr(obj, '_has_uncosted_lines', None)
        return bool((obj.cost_breakdown or {}).get('issues')) if annotated is None else annotated

    def get_has_standard(self, obj):
        return hasattr(obj, 'standard') and obj.standard is not None

    def get_is_published(self, obj):
        return bool(obj.inventory_recipe_id)

    def get_image_url(self, obj):
        return _absolute_image_url(self.context.get('request'), obj.image_url)


class DishRecipeDetailSerializer(HidesCostingFields, serializers.ModelSerializer):
    category      = MenuCategorySerializer(read_only=True)
    section       = SectionSerializer(read_only=True)
    service_style = ServiceStyleSerializer(read_only=True)
    approved_by   = ApproverSerializer(read_only=True)
    qa_approved_by = ApproverSerializer(read_only=True)
    allergens     = AllergenSerializer(many=True, read_only=True)
    ingredients   = DishRecipeIngredientSerializer(many=True, read_only=True)
    steps         = DishRecipeStepSerializer(many=True, read_only=True)
    standard      = DishStandardSerializer(read_only=True)
    food_cost_pct = serializers.SerializerMethodField()
    allergen_rollup = serializers.SerializerMethodField()
    price_history = DishPriceHistorySerializer(many=True, read_only=True)
    activity_log  = DishRecipeActivityLogSerializer(many=True, read_only=True)
    publish_stale = serializers.SerializerMethodField()
    image_url     = serializers.SerializerMethodField()
    branch_name   = serializers.SerializerMethodField()

    class Meta:
        model  = DishRecipe
        fields = [
            'id', 'name_en', 'name_ar', 'recipe_code', 'revision', 'revision_date',
            'branch_ref', 'branch_name', 'category', 'section',
            'service_style', 'allergens', 'allergen_rollup', 'pos_item_name', 'selling_price',
            'rating', 'rating_status', 'rating_date', 'taste_profile', 'image_url',
            'prep_time_minutes', 'expected_waste_pct',
            'include_labor_cost', 'labor_cost', 'cost', 'cost_breakdown', 'nutrition', 'food_cost_pct',
            'approved_by', 'qa_approved_by', 'approved_at', 'notes',
            'version', 'is_current', 'ingredients', 'steps', 'standard',
            'price_history', 'activity_log',
            'inventory_recipe_id', 'published_at', 'publish_error', 'publish_stale',
            'created_at', 'updated_at',
        ]

    def get_image_url(self, obj):
        return _absolute_image_url(self.context.get('request'), obj.image_url)

    def get_branch_name(self, obj):
        return obj.branch_ref.name_en if obj.branch_ref_id else ''

    def get_publish_stale(self, obj):
        # a > 1s gap is a real edit; sub-second is just the publish save itself
        if obj.published_at is None:
            return False
        return (obj.updated_at - obj.published_at).total_seconds() > 1

    def get_allergen_rollup(self, obj):
        return allergen_rollup(obj)

    def get_food_cost_pct(self, obj):
        fcp = (obj.cost_breakdown or {}).get('food_cost_pct')
        if fcp is not None:
            return fcp
        if obj.selling_price and obj.selling_price > 0:
            return round((obj.cost / obj.selling_price) * 100, 2)
        return None


class DishRecipeWriteSerializer(serializers.ModelSerializer):
    """
    Nested writable: ingredients/steps are replaced wholesale on every
    save (delete-and-recreate), same convention as inventory-platform's
    own DishRecipeWriteSerializer. `standard` is upserted separately.
    """
    ingredients = serializers.ListField(child=serializers.DictField(), write_only=True, required=False)
    steps       = serializers.ListField(child=serializers.DictField(), write_only=True, required=False)
    standard    = serializers.DictField(write_only=True, required=False, allow_null=True)
    allergens   = serializers.PrimaryKeyRelatedField(queryset=Allergen.objects.all(), many=True, required=False)
    # A picked file arrives as a base64 data: URI; '' removes the photo. A plain
    # link still goes through `image_url`. Not versioned — swapping the photo
    # isn't a recipe revision.
    image_data  = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model  = DishRecipe
        fields = [
            'name_en', 'name_ar', 'recipe_code', 'revision', 'revision_date',
            'branch_ref', 'category', 'section', 'service_style',
            'allergens', 'pos_item_name', 'selling_price',
            'rating', 'rating_status', 'rating_date', 'taste_profile',
            'image_url', 'image_data',
            'prep_time_minutes', 'expected_waste_pct', 'include_labor_cost',
            'approved_by', 'qa_approved_by', 'approved_at', 'notes',
            'ingredients', 'steps', 'standard',
        ]
        # labor_cost is recomputed on save, not accepted from the client

    def validate(self, attrs):
        """A scoped user can only write dishes within their branch scope; a
        singly-scoped user's new dishes default to that branch."""
        if 'ingredients' in attrs:
            attrs['ingredients'] = clean_ingredient_lines(attrs['ingredients'])
        self._check_brand_lists(attrs)
        request = self.context.get('request')
        if not request:
            return attrs
        access = access_for(request)
        scope = access.scope.branch_ids
        if access.is_superuser or scope is ALL:
            return attrs

        chosen = attrs.get('branch_ref')
        if chosen is None and self.instance is None and len(scope) == 1:
            chosen = Branch.objects.filter(id=next(iter(scope))).first()
            attrs['branch_ref'] = chosen
        effective = chosen or getattr(self.instance, 'branch_ref', None)
        if effective is None or str(effective.id) not in scope:
            raise serializers.ValidationError(
                {'branch_ref': 'This dish must belong to a branch you are assigned to.'})
        return attrs

    def _check_brand_lists(self, attrs):
        """A dish's category and section must come from its brand's list (see
        `brand_options`). Only checked when the value is new or the brand
        moved, so a dish saved before a brand got its list stays editable."""
        branch = attrs['branch_ref'] if 'branch_ref' in attrs else getattr(self.instance, 'branch_ref', None)
        moved = self.instance is None or (
            'branch_ref' in attrs and attrs['branch_ref'] != self.instance.branch_ref)
        errors = {}
        for field, model, noun in (('category', MenuCategory, 'category'), ('section', Section, 'section')):
            value = attrs.get(field)
            if value is None:
                continue
            changed = moved or value != getattr(self.instance, field, None)
            if changed and not brand_options(model, branch).filter(pk=value.pk).exists():
                where = f'the {branch.name_en} list' if branch else 'the list for dishes without a brand'
                errors[field] = f'"{value}" is not on {where} of {noun}s.'
        if errors:
            raise serializers.ValidationError(errors)

    def _save_ingredients(self, recipe, ingredient_data):
        for i, ing in enumerate(ingredient_data):
            DishRecipeIngredient.objects.create(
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
            DishRecipeStep.objects.create(
                recipe=recipe,
                step_number=s.get('step_number', i + 1),
                instruction=s['instruction'],
            )

    # DishStandard fields that must be an object/number/date or nothing —
    # an empty string from the client is coerced to NULL.
    _STANDARD_NULLABLE = {
        f.name for f in DishStandard._meta.get_fields()
        if getattr(f, 'is_relation', False) or f.get_internal_type() in (
            'DecimalField', 'IntegerField', 'PositiveIntegerField', 'DateField', 'DateTimeField',
        )
    }

    def _save_standard(self, recipe, standard_data):
        if standard_data is None:
            return
        cleaned = {
            k: (None if (k in self._STANDARD_NULLABLE and v in ('', None)) else v)
            for k, v in standard_data.items()
        }
        DishStandard.objects.update_or_create(dish_recipe=recipe, defaults=cleaned)

    def _changed_by(self):
        request = self.context.get('request')
        return getattr(getattr(request, 'user', None), 'username', '') if request else ''

    def _snapshot_price(self, recipe):
        DishPriceHistory.objects.create(dish_recipe=recipe, cost=recipe.cost, selling_price=recipe.selling_price)

    def _log(self, recipe, action_type, description='', changes=None, is_new_version=False):
        DishRecipeActivityLog.objects.create(
            recipe=recipe, action_type=action_type, description=description, changed_by=self._changed_by(),
            changes=changes or {}, version=recipe.version, is_new_version=is_new_version,
        )

    def _standard_values(self, recipe):
        return model_values(DishStandard.objects.filter(dish_recipe=recipe).first())

    def create(self, validated_data):
        ingredient_data = validated_data.pop('ingredients', [])
        step_data       = validated_data.pop('steps', [])
        standard_data   = validated_data.pop('standard', None)
        allergens       = validated_data.pop('allergens', [])
        image_data      = validated_data.pop('image_data', None)

        # the version code is the system's to assign, never the client's
        validated_data.pop('revision_date', None)
        validated_data['revision'] = version_code(1)
        recipe = DishRecipe(revision_date=timezone.localdate(), **validated_data)
        apply_cost(recipe, ingredient_data)      # sets cost / labor_cost / cost_breakdown
        apply_image_data(recipe, image_data)
        recipe.save()
        recipe.allergens.set(allergens)
        self._save_ingredients(recipe, ingredient_data)
        self._save_steps(recipe, step_data)
        self._save_standard(recipe, standard_data)
        self._snapshot_price(recipe)
        self._log(recipe, ActivityActionType.CREATED, is_new_version=True,
                  changes=diff_states(EMPTY_STATE, recipe_state(recipe)))
        return recipe

    def update(self, instance, validated_data):
        ingredient_data = validated_data.pop('ingredients', None)
        step_data       = validated_data.pop('steps', None)
        standard_data   = validated_data.pop('standard', None)
        allergens       = validated_data.pop('allergens', None)
        image_data      = validated_data.pop('image_data', None)

        old_cost, old_price = instance.cost, instance.selling_price
        before, standard_before = recipe_state(instance), self._standard_values(instance)

        versioned = edit_is_a_new_version(instance, validated_data, ingredient_data, step_data)
        validated_data.pop('revision', None)
        validated_data.pop('revision_date', None)
        if versioned:
            archive_current_version(instance)          # snapshot the pre-edit state
            instance.version = (instance.version or 1) + 1
            instance.revision = version_code(instance.version)
            instance.revision_date = timezone.localdate()

        for attr, val in validated_data.items():
            setattr(instance, attr, val)

        apply_image_data(instance, image_data)

        if ingredient_data is not None:
            instance.ingredients.all().delete()
            self._save_ingredients(instance, ingredient_data)

        if step_data is not None:
            instance.steps.all().delete()
            self._save_steps(instance, step_data)

        if allergens is not None:
            instance.allergens.set(allergens)

        # recompute against whatever the ingredients are now
        apply_cost(instance, ingredient_data if ingredient_data is not None
                             else list(instance.ingredients.all()))
        instance.save()
        if standard_data is not None:
            self._save_standard(instance, standard_data)

        if instance.cost != old_cost or instance.selling_price != old_price:
            self._snapshot_price(instance)

        # the view's prefetch predates this save — drop it so the response
        # (and the change record) read the lines as they are now
        instance._prefetched_objects_cache = {}
        changes = diff_states(before, recipe_state(instance))
        changes['fields'] += side_record_changes(
            'standard', standard_before, self._standard_values(instance)).get('fields', [])
        # a save that changed nothing leaves no entry in the change log
        if versioned or has_changes(changes):
            self._log(instance, ActivityActionType.UPDATED,
                      f'Revised to v{instance.version}' if versioned else '',
                      changes=changes, is_new_version=versioned)
        return instance
