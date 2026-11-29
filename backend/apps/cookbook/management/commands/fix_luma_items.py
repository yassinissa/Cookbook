"""
One-off (2026-11-29): finish the Luma cook-book load and unblock Sando's sauces.

  1. Create the 8 Green Hills in-house items the Luma cook book uses that
     inventory-platform doesn't have yet (values from the cook book's "Store
     Items" sheet, 2026-11-28). An item that already exists is skipped.
  2. Add their Cookbook conversions (spoon / piece weights from the same sheet);
     each save syncs to inventory-platform as usual.
  3. Point Luma's "Add Grill Chicken" at the existing inventory item `b2163`
     (the cook book wrote `B2163`; Cookbook matches SKUs exactly).
  4. Clear Sticker Sauce Rnd (B1253)'s pack size: inventory's PCS is one sticker
     (0.013 KWD), not a pack of 24 — that blocked the five Sando sauces.
  5. Delete the trial "LT ..." Luma dishes from October (owner's call).
  6. B2077 Onion Red Dice: 1 Tbs = 12 g (sheet) — for Sando My Burrito.
  7. Sando My Burrito "Crispy Chicken": B839 Chicken Breast 2 Pcs -> 60 g.

Steps 2-4 go through Cookbook's own API (audited, validated). Dry-run by
default: it only reports what it would do; --commit writes. Safe to run twice.

    python manage.py fix_luma_items
    python manage.py fix_luma_items --commit
"""
from django.conf import settings
from django.contrib.auth import get_user_model

from apps.cookbook.audit import AuditedCommand
from apps.cookbook.models import DishRecipe, ItemConversion, ModifierGroup, UnitScale
from apps.integrations.inventory_client import InventoryAPIError, InventoryClient

# sku, name, category, stock unit, unit cost (KWD per stock unit), shelf life
ITEMS = [
    ('B2162', 'Beef Sujok Mexican', 'prep', 'kg', '4.95', 1, 'M'),
    ('B2139', 'Ice Cream Mousse', 'dessert', 'kg', '3.35', 6, 'M'),
    ('B2190', 'Lemon Yellow Zest', 'produce', 'kg', '29.09', 1, 'D'),
    ('B2145', 'Milk Stock Fz', 'prep', 'l', '1.87', 1, 'M'),
    ('B2166', 'Pepperoncini Drained', 'prep', 'kg', '6.15', 7, 'D'),
    ('B2188', 'Sesami Seeds Mix', 'dry', 'kg', '6.52', 7, 'D'),
    ('B2143', 'Shrimp Med Headless Cleaned', 'seafood', 'kg', '7.109', 2, 'D'),
    ('B2146', 'Shrimp Stock Fz', 'prep', 'l', '1.85', 1, 'M'),
]
# sku: ([(label, quantity, unit code, gram equivalent)], grams per piece)
CONVERSIONS = {
    'B2162': ([('1 Tbs', 15, 'g', None)], 40),
    'B2139': ([('1 Tbs', 12, 'g', None)], None),
    'B2190': ([('1 Tbs', 6, 'g', None)], None),
    'B2145': ([('1 Tbs', 15, 'ml', 15)], None),
    'B2166': ([], 15),
    'B2188': ([('1 Tbs', 9, 'g', None)], None),
    'B2143': ([('1 Tbs', 16, 'g', None)], 28),
    'B2146': ([('1 Tbs', 15, 'ml', 15)], None),
}


class Command(AuditedCommand):
    help = ('One-off: the 8 missing Luma items + conversions, b2163, Sando sticker, '
            'trial LT dishes, B2077 Tbs, My Burrito chicken.')

    def add_arguments(self, parser):
        parser.add_argument('--commit', action='store_true')

    def handle(self, *args, **opts):
        commit = opts['commit']
        self.stdout.write('COMMIT' if commit else 'DRY RUN (nothing written; add --commit)')
        api = self._api()
        self._items(commit)
        self._conversions(api, commit)
        self._grill_chicken(api, commit)
        self._sticker(api, commit)
        self._trial_dishes(api, commit)
        self._red_onion(api, commit)
        self._my_burrito_chicken(api, commit)
        self._publish_blockers(api, commit)
        self._side_options(api, commit)

    # 8. what stopped 15 Luma dishes publishing on 2026-11-29 (cook book notes):
    #    B1369 BBQ Sauce "1 piece (1 L) = 1000 g"; B271 "1 Ts lemon skin = 2 g"
    #    (both uses are zest); B1464 "10 g jalapeno diced (1 Tbs)" (Buenos Aires
    #    Seabass line); B1489 shallot has no weight — 1 Tbs = 10 g like diced
    #    onion (it's used at 1/8 Ts, ~0.4 g).
    BLOCKER_LINES = {
        'B1369': ('1 Tbs', 15, 'ml', 15),
        'B271': ('1 Ts', 2, 'g', None),
        'B1464': ('1 Tbs', 10, 'g', None),
        'B1489': ('1 Tbs', 10, 'g', None),
    }

    def _publish_blockers(self, api, commit):
        self.stdout.write('== 8. conversions that blocked Luma publishing')
        units = {u.code: str(u.id) for u in UnitScale.objects.filter(code__in=('g', 'ml'))}
        for sku, (label, qty, unit, ge) in self.BLOCKER_LINES.items():
            conv = ItemConversion.objects.filter(item_sku=sku).first()
            if conv and conv.lines.filter(label__iexact=label).exists():
                self.stdout.write(f'  {sku}: already has a {label} line')
                continue
            what = f'{label} = {qty} {unit}' + (f' (= {ge} g)' if ge else '')
            if not commit:
                self.stdout.write(f'  {sku}: would add {what}')
                continue
            lines = [{'label': l.label, 'quantity': l.quantity, 'unit': str(l.unit_id),
                      'gram_equivalent': l.gram_equivalent} for l in conv.lines.all()] if conv else []
            lines.append({'label': label, 'quantity': qty, 'unit': units[unit], 'gram_equivalent': ge})
            if conv:
                res = api.patch(f'/api/cookbook/item-conversions/{sku}/', {'lines': lines}, format='json', secure=True)
            else:
                res = api.post('/api/cookbook/item-conversions/', {'item_sku': sku, 'lines': lines},
                               format='json', secure=True)
            self.stdout.write(f'  {sku}: {what} -> {res.status_code} {getattr(res, "data", {}).get("inventory_sync")}')

    def _side_options(self, api, commit):
        """9. The steak groups' "Mix Veggie" / "Cassava" side choices deduct the
        Luma side dish of the same name (was: a choice with no stock)."""
        self.stdout.write('== 9. Luma side choices -> the side dish recipe')
        sides = {}
        for name in ('Mix Veggie', 'Cassava'):
            dish = DishRecipe.objects.filter(branch_ref__slug='luma', name_en=name, is_current=True).first()
            if dish is None:
                continue
            merged = {}
            for i in dish.ingredients.select_related('unit'):
                key = i.item_sku
                if key in merged and merged[key]['unit'] == str(i.unit_id):
                    merged[key]['quantity'] += i.quantity
                elif key not in merged:
                    merged[key] = {'item_sku': i.item_sku, 'item_name_snapshot': i.item_name_snapshot,
                                   'quantity': i.quantity, 'unit': str(i.unit_id), 'direction': 'add'}
            sides[name] = list(merged.values())
        for group in ModifierGroup.objects.filter(name_en__startswith='Luma-'):
            targets = [o for o in group.options.all() if o.name_en in sides and not o.deltas.exists()]
            if not targets:
                continue
            names = ', '.join(o.name_en for o in targets)
            if not commit:
                self.stdout.write(f'  {group.name_en}: would give {names} their side recipe')
                continue
            data = api.get(f'/api/cookbook/modifier-groups/{group.id}/', secure=True).data
            options = []
            for o in data['options']:
                deltas = [{'item_sku': d['item_sku'], 'item_name_snapshot': d['item_name_snapshot'],
                           'quantity': d['quantity'], 'unit': str(d['unit']) if d['unit'] else None,
                           'direction': d['direction']} for d in o['deltas']]
                kind = o['kind']
                if o['name_en'] in sides and not deltas:
                    deltas, kind = [dict(x, quantity=str(x['quantity'])) for x in sides[o['name_en']]], 'addon'
                options.append({k: o[k] for k in ('id', 'name_en', 'name_ar', 'price_delta', 'pos_mods_string',
                                                  'variant_recipe', 'no_consumption_impact', 'is_available',
                                                  'sort_order')} | {'kind': kind, 'deltas': deltas})
            res = api.patch(f'/api/cookbook/modifier-groups/{group.id}/', {'options': options},
                            format='json', secure=True)
            self.stdout.write(f'  {group.name_en}: {names} -> {res.status_code}'
                              + ('' if res.status_code < 300 else f' {getattr(res, "data", "")}'))

    def _trial_dishes(self, api, commit):
        """5. The trial "LT ..." dishes from October (owner, 2026-11-29: delete).
        Their inventory-platform copies are left alone — no Lavu item has
        those names, so no sale ever matches them."""
        self.stdout.write('== 5. delete the trial "LT" Luma dishes')
        rows = list(DishRecipe.objects.filter(branch_ref__slug='luma', name_en__startswith='LT '))
        if not rows:
            self.stdout.write('  none left')
            return
        for d in rows:
            if not commit:
                self.stdout.write(f'  would delete {d.name_en} (v{d.version})')
                continue
            res = api.delete(f'/api/cookbook/dish-recipes/{d.id}/', secure=True)
            self.stdout.write(f'  {d.name_en} (v{d.version}) -> {res.status_code}')

    def _red_onion(self, api, commit):
        """6. B2077 Onion Red Dice: 1 Tbs = 12 g (cook book Store Items) — My
        Burrito's "Diced Onion" is 2 Tbs of it."""
        self.stdout.write('== 6. B2077 Onion Red Dice: 1 Tbs = 12 g')
        conv = ItemConversion.objects.filter(item_sku='B2077').first()
        if conv and conv.lines.filter(label__iexact='1 Tbs').exists():
            self.stdout.write('  already has a 1 Tbs line')
            return
        if not commit:
            self.stdout.write('  would add 1 Tbs = 12 g')
            return
        g = str(UnitScale.objects.get(code='g').id)
        lines = [{'label': l.label, 'quantity': l.quantity, 'unit': str(l.unit_id), 'gram_equivalent': l.gram_equivalent}
                 for l in conv.lines.all()] if conv else []
        lines.append({'label': '1 Tbs', 'quantity': 12, 'unit': g, 'gram_equivalent': None})
        if conv:
            res = api.patch('/api/cookbook/item-conversions/B2077/', {'lines': lines}, format='json', secure=True)
        else:
            res = api.post('/api/cookbook/item-conversions/', {'item_sku': 'B2077', 'lines': lines}, format='json', secure=True)
        self.stdout.write(f'  -> {res.status_code} {getattr(res, "data", {}).get("inventory_sync")}')

    def _my_burrito_chicken(self, api, commit):
        """7. Sando My Burrito "Crispy Chicken": owner (2026-11-29) keeps B839
        Chicken Breast. "2 Pcs" can't be deducted (inventory stocks it by the
        kg and 1 breast = 140 g would be 280 g), so it becomes 60 g — what the
        other Sando burritos use."""
        self.stdout.write('== 7. Sando My Burrito "Crispy Chicken" -> 60 g B839')
        group = ModifierGroup.objects.filter(name_en='Sando-My Burrito-Protein Options').first()
        opt = group and group.options.filter(name_en='Crispy Chicken').first()
        delta = opt and opt.deltas.filter(item_sku='B839').first()
        if delta is None:
            self.stdout.write('  option or B839 line not found, nothing changed')
            return
        if delta.unit and delta.unit.code == 'g' and delta.quantity == 60:
            self.stdout.write('  already 60 g')
            return
        if not commit:
            self.stdout.write(f'  would change {delta.quantity} {delta.unit.code if delta.unit else ""} -> 60 g')
            return
        g = str(UnitScale.objects.get(code='g').id)
        data = api.get(f'/api/cookbook/modifier-groups/{group.id}/', secure=True).data
        options = []
        for o in data['options']:
            deltas = [{'item_sku': d['item_sku'], 'item_name_snapshot': d['item_name_snapshot'],
                       'quantity': '60' if (str(o['id']) == str(opt.id) and d['item_sku'] == 'B839') else d['quantity'],
                       'unit': g if (str(o['id']) == str(opt.id) and d['item_sku'] == 'B839') else (str(d['unit']) if d['unit'] else None),
                       'direction': d['direction']} for d in o['deltas']]
            options.append({k: o[k] for k in ('id', 'name_en', 'name_ar', 'price_delta', 'kind', 'pos_mods_string',
                                              'variant_recipe', 'no_consumption_impact', 'is_available', 'sort_order')}
                           | {'deltas': deltas})
        res = api.patch(f'/api/cookbook/modifier-groups/{group.id}/', {'options': options}, format='json', secure=True)
        self.stdout.write(f'  -> {res.status_code}' + ('' if res.status_code < 300 else f' {getattr(res, "data", "")}'))

    def _api(self):
        from rest_framework.test import APIClient
        user = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by('id').first()
        host = next((h.lstrip('.') for h in settings.ALLOWED_HOSTS if h not in ('*', '')), 'localhost')
        client = APIClient(HTTP_HOST=host, HTTP_ACCEPT='application/json')
        client.force_authenticate(user)
        return client

    def _items(self, commit):
        self.stdout.write('== 1. inventory items')
        inv = InventoryClient()
        try:
            units = {u['code'].lower(): u['id'] for u in inv.get_units()}
        except InventoryAPIError as e:
            self.stdout.write(f'  inventory unreachable, nothing created: {e}')
            return
        for sku, name, cat, unit, cost, life, life_unit in ITEMS:
            found = [i for i in inv.search_items({'search': sku}).get('results', [])
                     if (i.get('sku') or '').upper() == sku]
            if found:
                self.stdout.write(f'  {sku} {name}: already in inventory, skipped')
                continue
            if not commit:
                self.stdout.write(f'  {sku} {name}: would create ({cat}, {cost} KWD/{unit}, {life}{life_unit})')
                continue
            try:
                inv._request('POST', '/items/', json={
                    'name_en': name, 'sku': sku, 'item_type': 'prepared_product', 'category': cat,
                    'unit': units[unit], 'unit_cost': cost,
                    'shelf_life_value': life, 'shelf_life_unit': life_unit, 'is_active': True})
                self.stdout.write(f'  {sku} {name}: created')
            except InventoryAPIError as e:
                self.stdout.write(f'  {sku} {name}: FAILED {e}')

    def _conversions(self, api, commit):
        self.stdout.write('== 2. Cookbook conversions')
        unit_id = {u.code: str(u.id) for u in UnitScale.objects.filter(code__in=('g', 'ml'))}
        for sku, (lines, gpp) in CONVERSIONS.items():
            body = {'lines': [{'label': lab, 'quantity': q, 'unit': unit_id[u], 'gram_equivalent': ge}
                              for lab, q, u, ge in lines]}
            if gpp:
                body['grams_per_piece'] = gpp
            what = ', '.join([f'{lab} = {q} {u}' for lab, q, u, _ in lines] + ([f'1 piece = {gpp} g'] if gpp else []))
            exists = ItemConversion.objects.filter(item_sku=sku).exists()
            if not commit:
                self.stdout.write(f'  {sku}: would {"update" if exists else "add"} {what}')
                continue
            if exists:
                res = api.patch(f'/api/cookbook/item-conversions/{sku}/', body, format='json', secure=True)
            else:
                res = api.post('/api/cookbook/item-conversions/', dict(body, item_sku=sku), format='json', secure=True)
            ok = res.status_code < 300 and hasattr(res, 'data')
            self.stdout.write(f'  {sku}: {what} -> {res.status_code} '
                              f'{res.data.get("inventory_sync") if ok else getattr(res, "data", "")}')

    def _grill_chicken(self, api, commit):
        self.stdout.write('== 3. Luma "Add Grill Chicken" -> b2163')
        dish = DishRecipe.objects.filter(branch_ref__slug='luma', name_en='Add Grill Chicken', is_current=True).first()
        if dish is None or not dish.ingredients.filter(item_sku='B2163').exists():
            self.stdout.write('  nothing to change')
            return
        if not commit:
            self.stdout.write('  would change B2163 -> b2163')
            return
        data = api.get(f'/api/cookbook/dish-recipes/{dish.id}/', secure=True).data
        lines = [{'order': i['order'], 'item_sku': 'b2163' if i['item_sku'] == 'B2163' else i['item_sku'],
                  'item_name_snapshot': i['item_name_snapshot'], 'prep_note': i['prep_note'],
                  'quantity': i['quantity'], 'unit': str(i['unit'])} for i in data['ingredients']]
        res = api.patch(f'/api/cookbook/dish-recipes/{dish.id}/', {'ingredients': lines}, format='json', secure=True)
        self.stdout.write(f'  -> {res.status_code}')

    def _sticker(self, api, commit):
        self.stdout.write('== 4. Sando sticker B1253')
        conv = ItemConversion.objects.filter(item_sku='B1253').first()
        if conv is None or not conv.pack_qty:
            self.stdout.write('  pack size already clear')
            return
        if not commit:
            self.stdout.write(f'  would clear "1 PCS = {conv.pack_qty}" (1 PCS = one sticker)')
            return
        res = api.patch('/api/cookbook/item-conversions/B1253/', {'pack_qty': None, 'pieces_per_pack': None},
                        format='json', secure=True)
        self.stdout.write(f'  -> {res.status_code} pack_qty={getattr(res, "data", {}).get("pack_qty")}')
