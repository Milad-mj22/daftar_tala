from django.db import migrations


def add_gold_percentage(apps, schema_editor):
    ChargeType = apps.get_model("invoices", "ChargeType")
    ChargeType.objects.using(schema_editor.connection.alias).get_or_create(
        name="درصد طلایی", basis="gold_752", defaults={"category": "labor", "order": 15},
    )


class Migration(migrations.Migration):
    dependencies = [("invoices", "0003_linecharge_gold_grams_alter_chargetype_basis_and_more")]
    operations = [migrations.RunPython(add_gold_percentage, migrations.RunPython.noop)]

