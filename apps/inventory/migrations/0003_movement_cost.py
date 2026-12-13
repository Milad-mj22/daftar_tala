from django.db import migrations, models
from django.db.models import deletion

from apps.core.models import ExactDecimal


def link_invoice_lines(apps, schema_editor):
    database = schema_editor.connection.alias
    movements = apps.get_model("inventory", "Movement").objects.using(database)
    lines = apps.get_model("invoices", "Line").objects.using(database)
    invoices = apps.get_model("invoices", "Invoice").objects.using(database)
    for invoice in invoices.values("pk", "kind").iterator():
        stock = list(movements.filter(kind="invoice", invoice_id=invoice["pk"]).order_by("pk"))
        items = list(lines.filter(invoice_id=invoice["pk"]).order_by("position"))
        sign = -1 if invoice["kind"] == "sale" else 1
        if len(stock) != len(items) or any(
            move.purity != line.purity or move.grams != line.grams.copy_sign(sign)
            for move, line in zip(stock, items)
        ):
            continue
        for move, line in zip(stock, items):
            move.invoice_line_id = line.pk
        movements.bulk_update(stock, ["invoice_line"])


def permit_finance_cost_updates(apps, schema_editor):
    database = schema_editor.connection.alias
    group = apps.get_model("auth", "Group").objects.using(database).filter(name="مدیر مالی").first()
    if group:
        permission = apps.get_model("auth", "Permission").objects.using(database).filter(
            content_type__app_label="inventory", content_type__model="movement", codename="change_movement",
        ).first()
        if permission:
            group.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0002_stockquote_currency"),
        ("invoices", "0006_invoice_gold_vat_rate_invoice_voided_on_and_more"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.AddField(
            model_name="movement", name="cost_amount", field=ExactDecimal(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="movement", name="cost_currency", field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name="movement", name="invoice_line",
            field=models.OneToOneField(blank=True, null=True, on_delete=deletion.PROTECT,
                                       related_name="stock_movement", to="invoices.line"),
        ),
        migrations.RunPython(link_invoice_lines, migrations.RunPython.noop),
        migrations.RunPython(permit_finance_cost_updates, migrations.RunPython.noop),
    ]
