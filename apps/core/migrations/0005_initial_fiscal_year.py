from decimal import Decimal
import jdatetime
from django.db import migrations
from django.db.models import Min
from django.utils import timezone


def initial_year(apps, schema_editor):
    alias = schema_editor.connection.alias
    earliest = timezone.localdate()
    for app, model in (("invoices", "Invoice"), ("settlements", "Settlement"), ("inventory", "Movement"),
                       ("accounting", "Entry"), ("conversions", "Conversion")):
        date = apps.get_model(app, model).objects.using(alias).aggregate(date=Min("date"))["date"]
        if date and date < earliest:
            earliest = date
    year = jdatetime.date.fromgregorian(date=earliest).year
    apps.get_model("core", "FiscalYear").objects.using(alias).get_or_create(
        starts_on=jdatetime.date(year, 1, 1).togregorian(),
        defaults={"name": f"سال مالی {year}", "gold_vat_rate": Decimal(10) if year == 1405 else None},
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0004_fiscalyear"), ("invoices", "0005_invoice_request_fingerprint"),
        ("accounting", "0003_alter_entry_kind"), ("inventory", "0002_stockquote_currency"),
        ("conversions", "0002_conversion_batch_conversion_voided_at"),
        ("settlements", "0002_settlement_currency"),
    ]
    operations = [migrations.RunPython(initial_year, migrations.RunPython.noop)]

