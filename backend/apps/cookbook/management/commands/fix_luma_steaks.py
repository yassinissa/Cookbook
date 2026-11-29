"""
One-off (2026-11-29): three Luma dishes deducted their steak twice. The cook
book recipe already holds the raw steak, and the cook choices were loaded as
add-ons carrying the same portion again.

  Grilled -> no stock impact (the raw steak is already in the recipe)
  Smoked  -> a swap: add the smoked steak, remove the raw one

Each step checks the value it expects and skips a row that has moved on. A
group is left alone if a current dish using it has ingredients but not that
raw steak: the swap would credit stock that was never deducted. Dry-run by
default; all-or-nothing; safe to run twice. Publishes nothing: re-publish the
dishes afterwards.

    python manage.py fix_luma_steaks
    python manage.py fix_luma_steaks --commit
"""
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import CommandError
from django.db import transaction

from apps.cookbook.audit import AuditedCommand
from apps.cookbook.models import ModifierGroup, UnitScale

# group: (grilled option, smoked option, raw sku, smoked sku, grams)
GROUPS = {
    'Luma-Tenderloin': ('Grilled Tenderloin', 'Smoked Tenderloin', 'B1703', 'B1711', 220),
    'Luma-Columbian': ('Grilled Tenderloin', 'Smoked Tenderloin', 'B1703', 'B1711', 220),
    'Luma-Beef Steak': ('+9 Grill', '+9 Smoke', 'B1704', 'B1713', 300),
}
OPTION_FIELDS = ('id', 'name_en', 'name_ar', 'price_delta', 'kind', 'pos_mods_string',
                 'variant_recipe', 'no_consumption_impact', 'is_available', 'sort_order')
DELTA_FIELDS = ('id', 'item_sku', 'item_name_snapshot', 'quantity', 'unit', 'direction')


def _is(option, *expected):
    """Do the option's deltas equal these (sku, grams, direction) rows?"""
    have = sorted((d.item_sku, d.quantity, d.unit.code if d.unit else '', d.direction)
                  for d in option.deltas.all())
    return have == sorted((sku, Decimal(q), 'g', direction) for sku, q, direction in expected)


class Command(AuditedCommand):
    help = 'One-off: stop three Luma dishes deducting their steak twice.'

    def add_arguments(self, parser):
        parser.add_argument('--commit', action='store_true')

    def handle(self, *args, **opts):
        self.stdout.write('COMMIT' if opts['commit'] else 'DRY RUN (nothing written; add --commit)')
        self.g = UnitScale.objects.get(code='g')
        self.api = self._client()
        with transaction.atomic():
            for name, spec in GROUPS.items():
                self._fix(name, *spec, commit=opts['commit'])

    def _client(self):
        from rest_framework.test import APIClient
        user = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by('id').first()
        if user is None:
            raise CommandError('No active superuser to act as.')
        host = next((h.lstrip('.') for h in settings.ALLOWED_HOSTS if h not in ('*', '')), 'localhost')
        client = APIClient(HTTP_HOST=host, HTTP_ACCEPT='application/json')
        client.force_authenticate(user)
        return client

    def _fix(self, name, grilled, smoked, raw_sku, smoked_sku, grams, *, commit):
        group = ModifierGroup.objects.filter(name_en=name).first()
        opts = {o.name_en: o for o in group.options.all()} if group else {}
        if grilled not in opts or smoked not in opts:
            self.stdout.write(f'  {name}: group or option not found, skipped')
            return
        swap = ((smoked_sku, grams, 'add'), (raw_sku, grams, 'remove'))
        if opts[grilled].no_consumption_impact and _is(opts[grilled]) and _is(opts[smoked], *swap):
            self.stdout.write(f'  {name}: already fixed')
            return
        if not (_is(opts[grilled], (raw_sku, grams, 'add')) and _is(opts[smoked], (smoked_sku, grams, 'add'))):
            self.stdout.write(f'  {name}: changed since, skipped')
            return
        for use in group.dish_uses.select_related('dish'):
            dish = use.dish
            if dish.is_current and dish.ingredients.exists() and not dish.ingredients.filter(
                    item_sku=raw_sku, quantity=grams, unit=self.g).exists():
                self.stdout.write(f'  {name}: {dish.name_en} has no {grams} g {raw_sku}, skipped')
                return
        what = f'{grilled} -> no stock; {smoked} -> swap {grams} g {raw_sku} for {smoked_sku}'
        if not commit:
            self.stdout.write(f'  {name}: would set {what}')
            return
        url = f'/api/cookbook/modifier-groups/{group.id}/'
        raw_name = opts[grilled].deltas.first().item_name_snapshot
        options = []
        for o in self.api.get(url, secure=True).data['options']:
            row = {k: o[k] for k in OPTION_FIELDS}
            row['deltas'] = [{k: d[k] for k in DELTA_FIELDS} for d in o['deltas']]
            if o['name_en'] == grilled:
                row.update(deltas=[], no_consumption_impact=True)
            elif o['name_en'] == smoked:
                row['deltas'].append({'item_sku': raw_sku, 'item_name_snapshot': raw_name,
                                      'quantity': str(grams), 'unit': str(self.g.id), 'direction': 'remove'})
            options.append(row)
        res = self.api.patch(url, {'options': options}, format='json', secure=True)
        if res.status_code != 200:
            raise CommandError(f'{name}: {res.status_code} {getattr(res, "data", "")}')
        self.stdout.write(f'  {name}: {what}')
