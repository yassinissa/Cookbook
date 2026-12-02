"""
Load a brand's menu — dishes, its category/section lists, POS modifier groups
and which dish carries which group — from a JSON bundle built off the brand's
cook book + "Menu POS Applications" workbooks.

    python manage.py load_menu_bundle luma_bundle.json             # dry run
    python manage.py load_menu_bundle luma_bundle.json --commit

Everything goes through Cookbook's own API endpoints, as `--user` (default: the
first active superuser), so validation, costing, versioning and the activity
logs are exactly what the screens do. A dry run performs the whole load inside
a transaction and rolls it back: every row is really validated, nothing stays.

Idempotent: a dish is matched by (brand, English name) among current
versions and updated (a real change makes a new version, as in the editor);
a group by its name, its options by name. Nothing is deleted — dishes or
options no longer in the bundle are left alone and listed.

Bundle shape (all keys required unless noted):
  branch      brand slug
  categories  [{name, name_ar}]     — become the brand's own category list
  sections    [name]                — added to the brand's own section list
  dishes      [{key, name_en, name_ar, pos_item_name, selling_price, category,
                section, prep_time_minutes, expected_waste_pct,
                include_labor_cost, taste_profile, notes,
                ingredients: [{order, item_sku, item_name_snapshot, prep_note,
                               quantity, unit(code)}],
                steps: [{step_number, instruction}]}]
  groups      [{name_en, name_ar, options: [{name_en, name_ar, price_delta,
                kind, pos_mods_string, no_consumption_impact,
                variant_key (dish key, for kind=type),
                deltas: [{item_sku, item_name_snapshot, quantity, unit(code),
                          direction}]}]}]
  attach      [{dish (key), groups: [{group (name — in `groups`, or already in
                Cookbook), default_role}]}]
  conversions (optional) [{item_sku, lines: [{label ("1 Pcs"), quantity, unit(code)}]}]
                — an item's own measure lines, loaded before the dishes so
                they cost with them. A line is only ADDED when the item has
                no line for that unit yet: hand-entered values always win.
                Saving one syncs it to inventory-platform (as the screen
                does); a dry run skips that push.

After the load every bundle dish's costing problems (unknown SKU, no price, no
conversion) are listed, so a dry run shows what would not cost or publish.
"""
import json
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import CommandError
from django.db import transaction

from apps.cookbook.audit import AuditedCommand
from apps.cookbook.costing import LABEL_UNIT_CODE
from apps.cookbook.parsing import label_parts
from apps.cookbook.models import (
    Branch, DishRecipe, DishRecipeActivityLog, ItemConversion, MenuCategory, ModifierGroup, Section,
    UnitScale,
)
from apps.cookbook.views import ItemConversionViewSet

API = '/api/cookbook'


class _DryRun(Exception):
    pass


class Command(AuditedCommand):
    help = 'Load a brand menu bundle (dishes, lists, modifier groups) through the API.'

    def add_arguments(self, parser):
        parser.add_argument('bundle')
        parser.add_argument('--commit', action='store_true', help='Keep the changes (default: dry run).')
        parser.add_argument('--user', help='Username to act as (default: first active superuser).')

    # ── plumbing ──────────────────────────────────────────────────────────
    def _client(self, username):
        from rest_framework.test import APIClient
        User = get_user_model()
        qs = User.objects.filter(is_active=True)
        user = qs.filter(username=username).first() if username else qs.filter(is_superuser=True).order_by('id').first()
        if user is None:
            raise CommandError(f'No user {username!r}' if username else 'No active superuser to act as; pass --user.')
        host = next((h.lstrip('.') for h in settings.ALLOWED_HOSTS if h not in ('*', '')), 'localhost')
        client = APIClient(HTTP_HOST=host, HTTP_ACCEPT='application/json')
        client.force_authenticate(user)
        return client, user

    def _call(self, method, url, data=None):
        # secure=True: production redirects plain-http requests to https
        # (SECURE_SSL_REDIRECT), which would come back as a 301, not the view
        res = getattr(self.client, method)(url, data, format='json', secure=True)
        if res.status_code >= 300 or not hasattr(res, 'data'):
            body = getattr(res, 'data', None) or res.content[:400]
            return None, f'{res.status_code} {body}'
        return res.data, None

    def _fail(self, what, err):
        self.errors.append(f'{what}: {err}')

    # ── main ──────────────────────────────────────────────────────────────
    def handle(self, *args, **opts):
        with open(opts['bundle'], encoding='utf-8') as fh:
            b = json.load(fh)
        self.client, user = self._client(opts.get('user'))
        self.errors, self.notes = [], []
        self.stats = dict(dish_created=0, dish_updated=0, dish_unchanged=0, groups_created=0,
                          groups_updated=0, attached=0, categories_created=0, conversion_lines_added=0)
        self.stdout.write(f"{'COMMIT' if opts['commit'] else 'DRY RUN'} as {user.username}: "
                          f"{len(b['dishes'])} dishes, {len(b['groups'])} groups")
        from apps.cookbook.services import inventory_items_snapshot
        # a dry run must not push conversion tables to inventory-platform
        no_push = mock.patch.object(ItemConversionViewSet, '_sync', lambda _self, sku: {'ok': None, 'dry_run': True})
        try:
            with inventory_items_snapshot() as items, transaction.atomic():
                self.stdout.write(f'inventory items fetched once for the whole load: {len(items)}')
                if not opts['commit']:
                    no_push.start()
                try:
                    self._load(b)
                finally:
                    if not opts['commit']:
                        no_push.stop()
                if not opts['commit']:
                    raise _DryRun()
        except _DryRun:
            pass
        self._report(opts['commit'])

    def _load(self, b):
        branch = Branch.objects.filter(slug=b['branch']).first()
        if branch is None:
            raise CommandError(f"No brand with slug {b['branch']!r}")
        self.units = {u.code: u.id for u in UnitScale.objects.all()}
        cats, secs = self._lists(branch, b)
        for c in b.get('conversions', []):
            self._conversion(c)
        dish_ids = {}
        for d in b['dishes']:
            dish_ids[d['key']] = self._dish(branch, d, cats, secs)
        group_ids = {}
        for g in b['groups']:
            group_ids[g['name_en']] = self._group(g, dish_ids)
        for a in b['attach']:
            did = dish_ids.get(a['dish'])
            for r in a['groups']:
                # an update bundle can hang an existing group on a new dish
                # without carrying (and so overwriting) the group itself
                if r['group'] not in group_ids:
                    found = ModifierGroup.objects.filter(name_en=r['group']).first()
                    group_ids[r['group']] = found.id if found else None
            rows = [{'group': str(group_ids[r['group']]), 'default_role': r['default_role'], 'sort_order': i}
                    for i, r in enumerate(a['groups']) if group_ids.get(r['group'])]
            if not did or not rows:
                self._fail(f"attach {a['dish']}", 'dish or group missing')
                continue
            _, err = self._call('patch', f'{API}/dish-modifiers/{did}/', {'groups': rows})
            if err:
                self._fail(f"attach {a['dish']}", err)
            else:
                self.stats['attached'] += 1
        self.cost_issues = []
        for d in b['dishes']:
            dish = DishRecipe.objects.filter(id=dish_ids.get(d['key'])).first() if dish_ids.get(d['key']) else None
            for i in ((dish.cost_breakdown or {}).get('issues') or []) if dish else []:
                self.cost_issues.append(f"{d['name_en']}: {i.get('sku')} {i.get('status')} — {i.get('detail')}")

    def _conversion(self, c):
        """Add the item's missing measure lines; never touch an existing one."""
        sku = c['item_sku']
        conv = ItemConversion.objects.filter(item_sku__iexact=sku).prefetch_related('lines__unit').first()
        have = set()
        lines = []
        for ln in (conv.lines.all() if conv else []):
            word = label_parts(ln.label)[1]
            have.add(LABEL_UNIT_CODE.get((word or '').lower()))
            lines.append({'label': ln.label, 'quantity': ln.quantity, 'unit': str(ln.unit_id) if ln.unit_id else None,
                          'gram_equivalent': ln.gram_equivalent})
        added = []
        for ln in c['lines']:
            code = LABEL_UNIT_CODE.get((label_parts(ln['label'])[1] or '').lower())
            uid = self.units.get(ln['unit'])
            if code is None or uid is None:
                self._fail(f'conversion {sku}', f"can't read {ln['label']!r} = {ln['unit']!r}")
                continue
            if code in have:
                continue
            have.add(code)
            lines.append({'label': ln['label'], 'quantity': ln['quantity'], 'unit': str(uid), 'gram_equivalent': None})
            added.append(f"{ln['label']} = {ln['quantity']} {ln['unit']}")
        if not added:
            return
        if conv:
            _, err = self._call('patch', f'{API}/item-conversions/{conv.item_sku}/', {'lines': lines})
        else:
            _, err = self._call('post', f'{API}/item-conversions/', {'item_sku': sku, 'lines': lines})
        if err:
            self._fail(f'conversion {sku}', err)
            return
        self.stats['conversion_lines_added'] += len(added)
        self.notes.append(f"conversion {sku}: added {', '.join(added)}")

    def _lists(self, branch, b):
        """The brand's own category + section lists (Brands screen semantics)."""
        cats = {}
        for c in b['categories']:
            name = c['name']
            obj = MenuCategory.objects.filter(name__iexact=name).first()
            if obj is not None and not obj.branches.exists() and not obj.branches.filter(id=branch.id).exists():
                # a shared category (no brand) is what every brand without its
                # own list picks from — adding it to this brand's list would
                # take it away from them. This brand gets its own copy instead.
                name = f'{c["name"]} ({branch.name_en})'
                self.notes.append(f'category "{c["name"]}" is shared by the other brands; '
                                  f'{branch.name_en} gets its own "{name}"')
                obj = MenuCategory.objects.filter(name__iexact=name).first()
            if obj is None:
                data, err = self._call('post', f'{API}/reference/categories/',
                                       {'name': name, 'name_ar': c.get('name_ar', ''),
                                        'branch_ids': [branch.id]})
                if err:
                    self._fail(f"category {c['name']}", err)
                    continue
                self.stats['categories_created'] += 1
                cats[c['name']] = data['id']
            else:
                cats[c['name']] = obj.id
        secs = {}
        for name in b['sections']:
            obj = Section.objects.filter(name__iexact=name).first()
            if obj is None:
                self._fail(f'section {name}', 'no such section (create it on the Brands screen first)')
            elif not obj.branches.exists():
                # same reason as categories; a section carries labour costing,
                # so it isn't copied — add it to the brand by hand if wanted
                self._fail(f'section {name}', 'is shared by the brands without a list of their own; '
                           'adding it here would take it away from them — assign it on the Brands screen')
            else:
                secs[name] = obj.id
        keep_c = list(branch.menu_categories.values_list('id', flat=True)) if hasattr(branch, 'menu_categories') else []
        keep_s = list(branch.sections.values_list('id', flat=True)) if hasattr(branch, 'sections') else []
        _, err = self._call('patch', f'{API}/reference/branches/{branch.id}/', {
            'category_ids': sorted({str(x) for x in keep_c} | {str(x) for x in cats.values()}),
            'section_ids': sorted({str(x) for x in keep_s} | {str(x) for x in secs.values()}),
        })
        if err:
            self._fail('brand lists', err)
        return cats, secs

    def _dish(self, branch, d, cats, secs):
        lines = []
        for i in d['ingredients']:
            uid = self.units.get(i['unit'])
            if uid is None:
                self._fail(f"{d['name_en']} / {i['item_sku']}", f"unknown unit {i['unit']!r}")
                continue
            lines.append({**{k: i[k] for k in ('order', 'item_sku', 'item_name_snapshot', 'prep_note', 'quantity')},
                          'unit': str(uid)})
        payload = {
            'name_en': d['name_en'], 'name_ar': d.get('name_ar', ''), 'branch_ref': branch.id,
            'pos_item_name': d.get('pos_item_name') or '', 'selling_price': d.get('selling_price'),
            'category': cats.get(d['category']), 'section': secs.get(d.get('section')),
            'prep_time_minutes': d.get('prep_time_minutes'), 'expected_waste_pct': d.get('expected_waste_pct') or 0,
            'include_labor_cost': bool(d.get('include_labor_cost')), 'taste_profile': d.get('taste_profile', ''),
            'notes': d.get('notes', ''), 'ingredients': lines, 'steps': d.get('steps', []),
        }
        existing = DishRecipe.objects.filter(branch_ref=branch, name_en=d['name_en'], is_current=True).first()
        if existing:
            # a save that changes nothing writes no activity row (versioning.py)
            logs = DishRecipeActivityLog.objects.filter(recipe__lineage_key=existing.lineage_key)
            before = logs.count()
            data, err = self._call('put', f'{API}/dish-recipes/{existing.id}/', payload)
            if err:
                self._fail(f"dish {d['name_en']}", err)
                return existing.id
            cur = DishRecipe.objects.filter(branch_ref=branch, name_en=d['name_en'], is_current=True).first()
            changed = cur.id != existing.id or logs.count() != before
            self.stats['dish_updated' if changed else 'dish_unchanged'] += 1
            return cur.id
        data, err = self._call('post', f'{API}/dish-recipes/', payload)
        if err:
            self._fail(f"dish {d['name_en']}", err)
            return None
        self.stats['dish_created'] += 1
        return data['id']

    def _group(self, g, dish_ids):
        existing = ModifierGroup.objects.filter(name_en=g['name_en']).first()
        old = {o.name_en: o.id for o in existing.options.all()} if existing else {}
        options = []
        for n, o in enumerate(g['options']):
            deltas = []
            for dl in o.get('deltas', []):
                uid = self.units.get(dl['unit'])
                if uid is None:
                    self._fail(f"{g['name_en']} / {o['name_en']}", f"unknown unit {dl['unit']!r}")
                    continue
                deltas.append({'item_sku': dl['item_sku'], 'item_name_snapshot': dl.get('item_name_snapshot', ''),
                               'quantity': dl['quantity'], 'unit': str(uid), 'direction': dl.get('direction', 'add')})
            opt = {'name_en': o['name_en'], 'name_ar': o.get('name_ar', ''), 'price_delta': o.get('price_delta') or 0,
                   'kind': o['kind'], 'pos_mods_string': o.get('pos_mods_string', ''),
                   'no_consumption_impact': bool(o.get('no_consumption_impact')), 'deltas': deltas,
                   'sort_order': n, 'variant_recipe': None}
            if o['kind'] == 'type':
                vid = dish_ids.get(o.get('variant_key'))
                if not vid:
                    self._fail(f"{g['name_en']} / {o['name_en']}", f"variant dish {o.get('variant_key')!r} not loaded")
                opt['variant_recipe'] = str(vid) if vid else None
            if o['name_en'] in old:
                opt['id'] = str(old[o['name_en']])
            options.append(opt)
        payload = {'name_en': g['name_en'], 'name_ar': g.get('name_ar', ''), 'options': options}
        if existing:
            _, err = self._call('put', f'{API}/modifier-groups/{existing.id}/', payload)
            self.stats['groups_updated'] += 0 if err else 1
            if err:
                self._fail(f"group {g['name_en']}", err)
            return existing.id
        data, err = self._call('post', f'{API}/modifier-groups/', payload)
        if err:
            self._fail(f"group {g['name_en']}", err)
            return None
        self.stats['groups_created'] += 1
        return data['id']

    def _report(self, committed):
        for k, v in self.stats.items():
            self.stdout.write(f'  {k:20} {v}')
        for n in self.notes:
            self.stdout.write(f'  note: {n}')
        issues = getattr(self, 'cost_issues', [])
        self.stdout.write(f'{len(issues)} costing issue(s) on the bundle dishes' + (':' if issues else '.'))
        for i in issues:
            self.stdout.write(f'  - {i}')
        if self.errors:
            self.stdout.write(self.style.ERROR(f'{len(self.errors)} error(s):'))
            for e in self.errors:
                self.stdout.write(f'  - {e}')
        verdict = 'Committed.' if committed else 'Dry run: rolled back, nothing kept. Re-run with --commit.'
        self.stdout.write(self.style.SUCCESS(verdict) if not self.errors else verdict)
