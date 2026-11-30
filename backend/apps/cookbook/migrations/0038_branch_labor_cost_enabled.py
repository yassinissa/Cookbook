"""
Branch.labor_cost_enabled — and off for Luma and Sando (owner, 2026-11-30: no
labour in their costs for now). Stored costs follow on the next hourly
recalculate_costs run.
"""
from django.db import migrations, models


def forwards(apps, schema_editor):
    Branch = apps.get_model('cookbook', 'Branch')
    Branch.objects.filter(slug__in=['luma', 'sando']).update(labor_cost_enabled=False)


class Migration(migrations.Migration):

    dependencies = [
        ('cookbook', '0037_menucategory_is_modifier'),
    ]

    operations = [
        migrations.AddField(
            model_name='branch',
            name='labor_cost_enabled',
            field=models.BooleanField(default=True, help_text="Off = labour is left out of every recipe cost of this brand, whatever the recipe says. The recipe's own setting is kept for when it is back on."),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
