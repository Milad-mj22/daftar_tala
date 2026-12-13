from decimal import Decimal
from django.db import migrations


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    apps.get_model("core", "Shop").objects.using(alias).get_or_create(pk=1)
    units = apps.get_model("units", "Unit").objects.using(alias)
    for code, name, grams in [("gram", "گرم", "1"), ("sot", "سوت", ".001"), ("mithqal", "مثقال", "4.608")]:
        units.get_or_create(code=code, defaults={"name": name, "grams": Decimal(grams)})
    purities = apps.get_model("gold", "Purity").objects.using(alias)
    for value in (735, 740, 750, 752, 995, 999):
        purities.get_or_create(value=value, defaults={"title": "طلای ۱۸ عیار" if value == 750 else "طلا"})
    methods = apps.get_model("settlements", "Method").objects.using(alias)
    for name, instrument in [("نقدی", "cash"), ("کارت‌خوان", "cash"), ("انتقال بانکی", "cash"),
                             ("دلار", "usd"), ("طلا", "gold")]:
        methods.get_or_create(name=name, defaults={"instrument": instrument})
    charges = apps.get_model("invoices", "ChargeType").objects.using(alias)
    for order, name, category, basis, subtract in [
        (10, "اجرت", "labor", "base", False), (20, "سود", "profit", "running", False),
        (30, "کارمزد", "fee", "base", False), (40, "تخفیف", "discount", "base", True),
        (50, "مالیات", "tax", "running", False),
    ]:
        charges.get_or_create(name=name, defaults={
            "order": order, "category": category, "basis": basis, "subtract": subtract,
        })


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"), ("gold", "0001_initial"), ("units", "0001_initial"),
        ("invoices", "0001_initial"), ("settlements", "0001_initial"),
    ]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]

