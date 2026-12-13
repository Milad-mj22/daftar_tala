import uuid
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from apps.accounting.models import Entry
from apps.accounting.services import reverse_entries
from apps.core.audit import audit
from apps.core.fiscal import validate_fiscal_write
from apps.gold.calculations import ZERO, convert_weight, exact_arithmetic, grams_from
from apps.inventory.models import Movement
from apps.inventory.services import reverse_movements
from apps.invoices.models import Invoice
from apps.settlements.models import Instrument
from .models import Conversion


@transaction.atomic
@exact_arithmetic
def record_batch(header, items, user, fiscal_year=None):
    validate_fiscal_write(fiscal_year, header["date"])
    existing_batch = list(Conversion.objects.filter(batch=header["token"]).order_by("pk"))
    if existing_batch:
        return existing_batch
    if not items:
        raise ValidationError("حداقل یک تبدیل وارد کنید.")
    invoice = header["invoice"]
    contact = header["contact"]
    if invoice:
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if invoice.voided_at or (contact and invoice.contact_id != contact.pk):
            raise ValidationError("فاکتور باید معتبر و متعلق به طرف حساب انتخاب‌شده باشد.")
        contact = invoice.contact
    account = int(header["account"] or 0)
    if account and not contact:
        raise ValidationError("برای ثبت در دفتر حساب، طرف حساب الزامی است.")
    conversions = []
    for index, item in enumerate(items):
        token = uuid.uuid5(header["token"], str(index))
        existing = Conversion.objects.filter(token=token).first()
        if existing:
            conversions.append(existing)
            continue
        source, target, unit = item["source"], item["target"], item["unit"]
        if source.value == target.value:
            raise ValidationError("عیار مبدأ و مقصد باید متفاوت باشند.")
        before = grams_from(item["weight"], unit.grams)
        after = convert_weight(before, source.value, target.value)
        if min(before, after) <= ZERO:
            raise ValidationError("وزن تبدیل کمتر از حداقل دقت سیستم است.")
        record = Conversion.objects.create(
            token=token, batch=header["token"], date=header["date"], contact=contact, invoice=invoice,
            source=source.value, target=target.value,
            input_weight=item["weight"], unit=unit.name, unit_factor=unit.grams, before=before, after=after,
            difference=after-before, account=account, inventory=header["inventory"], notes=header["notes"],
            created_by=user,
        )
        for purity, amount in [(source.value, -before), (target.value, after)]:
            if account:
                Entry.objects.create(
                    conversion=record, invoice=invoice, contact=contact, date=record.date, kind=Entry.Kind.CONVERSION,
                    instrument=Instrument.GOLD, purity=purity, amount=account * amount, created_by=user,
                )
            if header["inventory"]:
                Movement.objects.create(
                    conversion=record, invoice=invoice, date=record.date, kind=Movement.Kind.CONVERSION,
                    purity=purity, grams=amount, created_by=user,
                )
        audit(user, record, "تبدیل عیار", f"{source.value} → {target.value}")
        conversions.append(record)
    return conversions


def reverse_linked_conversions(invoice, user, reason, date=None):
    for record in Conversion.objects.filter(invoice=invoice, voided_at__isnull=True):
        reverse_entries(Entry.objects.filter(conversion=record), user, reason, date)
        reverse_movements(Movement.objects.filter(conversion=record), user, reason, date)
        record.voided_at = timezone.now()
        record.save(update_fields=["voided_at", "updated_at"])
        audit(user, record, "ابطال تبدیل مرتبط", reason)

