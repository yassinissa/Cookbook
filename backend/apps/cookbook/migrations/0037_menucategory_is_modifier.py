"""
MenuCategory.is_modifier — categories of POS modifier / add-on portions, left
out of the branch food cost %. Flags the Forced / Optional Modifier categories
(and the per-brand copies load_menu_bundle makes), plus Luma's "Sauces", which
holds its sauce and protein add-ons. Other brands' sauce lists are not touched.
"""
from django.db import migrations, models
from django.db.models import Q


def forwards(apps, schema_editor):
    MenuCategory = apps.get_model('cookbook', 'MenuCategory')
    MenuCategory.objects.filter(
        Q(name__istartswith='Forced Modifier') | Q(name__istartswith='Optional Modifier')
    ).update(is_modifier=True)
    for cat in MenuCategory.objects.filter(name__istartswith='Sauces', branches__slug='luma').distinct():
        if cat.branches.count() == 1:
            cat.is_modifier = True
            cat.save(update_fields=['is_modifier'])


class Migration(migrations.Migration):

    dependencies = [
        ('cookbook', '0036_productionrecipe_branch_ref_productionrecipe_kind'),
    ]

    operations = [
        migrations.AddField(
            model_name='menucategory',
            name='is_modifier',
            field=models.BooleanField(default=False, help_text='Holds POS modifier / add-on portions, not dishes — left out of the branch food cost % (the dish already carries the cost).'),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
