"""The over-target list as an Excel sheet: what to look at, dish by dish."""
from decimal import ROUND_UP, Decimal

from django.utils import timezone
from rest_framework.views import APIView

from apps.accounts.access import ALL, access_for
from apps.accounts.permissions import capability_required

from .exports import xlsx_response
from .models import DishRecipe
from .reporting import TARGET_PCT, dish_food_cost_pct

PRICE_STEP = Decimal('0.050')
TOP = 3

COLUMNS = [
    ('Branch', 12), ('Category', 22), ('Dish', 34), ('Dish (Arabic)', 26),
    ('Cost (KWD)', 11), ('Price (KWD)', 11), ('Food cost %', 11),
    (f'Price for {TARGET_PCT}% (KWD)', 14), ('Price change (KWD)', 13),
    (f'Or cut cost by (KWD) for {TARGET_PCT}%', 17),
    *[c for n in range(1, TOP + 1)
      for c in ((f'Ingredient {n}', 28), (f'Cost {n} (KWD)', 11), (f'Share {n} %', 9))],
    ('Lines with no cost', 12),
]


def _dec(value):
    return Decimal(str(value or 0))


def over_target_row(dish, pct):
    """`pct` is the stored food cost; everything else follows from it, so the
    sheet can't disagree with the % on screen."""
    price = dish.selling_price
    cost = price * pct / 100
    goal = (cost * 100 / TARGET_PCT / PRICE_STEP).to_integral_value(ROUND_UP) * PRICE_STEP
    lines = (dish.cost_breakdown or {}).get('lines') or []
    names = {i.item_sku: i.item_name_snapshot for i in dish.ingredients.all()}
    total = sum(_dec(line.get('amount')) for line in lines)
    top = sorted(lines, key=lambda line: _dec(line.get('amount')), reverse=True)[:TOP]
    cells = []
    for line in top:
        amount = _dec(line.get('amount'))
        cells += [names.get(line.get('sku')) or line.get('sku'), float(amount),
                  float(round(amount / total * 100, 1)) if total else None]
    cells += [None] * (TOP * 3 - len(cells))
    return [
        dish.branch_ref.name_en if dish.branch_ref else '', dish.category.name if dish.category else '',
        dish.name_en, dish.name_ar,
        float(round(cost, 3)), float(price), float(round(pct, 1)),
        float(goal), float(goal - price), float(round(cost - price * TARGET_PCT / 100, 3)),
        *cells,
        sum(1 for line in lines if line.get('status') != 'ok'),
    ]


class OverTargetExportView(APIView):
    """GET /api/cookbook/over-target/export/?branch=<name> — .xlsx of every
    current dish above the food-cost target, worst first, in the caller's
    branches. One sheet for all, then one per branch."""
    permission_classes = [capability_required(default='costing.view')]

    def get(self, request):
        access = access_for(request)
        qs = (DishRecipe.objects.filter(is_current=True, selling_price__gt=0)
              .select_related('branch_ref', 'category').prefetch_related('ingredients'))
        if not access.is_superuser and access.scope.branch_ids is not ALL:
            qs = qs.filter(branch_ref_id__in=list(access.scope.branch_ids))
        if request.query_params.get('branch'):
            qs = qs.filter(branch_ref__name_en=request.query_params['branch'])
        over = [(pct, d) for d in qs if (pct := dish_food_cost_pct(d)) is not None and pct > TARGET_PCT]
        over.sort(key=lambda x: -x[0])
        rows = [over_target_row(d, pct) for pct, d in over]

        sheets = [('All', COLUMNS, rows)]
        branches = sorted({r[0] for r in rows if r[0]})
        if len(branches) > 1:
            # Excel: 31 characters, none of []:*?/\
            clean = str.maketrans({c: ' ' for c in '[]:*?/\\'})
            sheets += [(b.translate(clean)[:31], COLUMNS, [r for r in rows if r[0] == b]) for b in branches]
        stamp = timezone.localtime().strftime('%Y-%m-%d')
        return xlsx_response(sheets, f'cookbook-over-{TARGET_PCT}pct_{stamp}.xlsx',
                             f'Dishes over {TARGET_PCT}% food cost, {stamp}')
