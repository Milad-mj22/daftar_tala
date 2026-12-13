from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounting.models import Entry
from apps.accounting.services import reverse_entries
from apps.core.audit import audit
from apps.core.fiscal import validate_fiscal_write
from apps.core.models import Shop
from apps.gold.calculations import ZERO, convert_weight, exact_arithmetic, grams_from, rounded, weight_in
from apps.inventory.models import Movement
from apps.inventory.services import reverse_movements
from apps.invoices.models import Invoice, InvoiceType
from .models import Instrument, Settlement


@transaction.atomic
@exact_arithmetic
def record_settlement(data, user, invoice=None, fiscal_year=None):
    validate_fiscal_write(fiscal_year, data["date"])
    if invoice:
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    existing = Settlement.objects.filter(token=data["token"]).first()
    if existing:
        if existing.invoice_id != (invoice.pk if invoice else None):
            raise ValidationError("شناسه ثبت در سند دیگری استفاده شده است.")
        return existing
    shop = Shop.current()
    method = data["method"]
    instrument = method.instrument
    amount = data["amount"]
    date = data["date"]
    if amount <= ZERO or not method.active:
        raise ValidationError("مقدار و روش تسویه معتبر نیست.")
    contact = invoice.contact if invoice else data["contact"]
    if not contact or (not invoice and not contact.active):
        raise ValidationError("طرف حساب فعال را انتخاب کنید.")
    if invoice and (invoice.voided_at or date < invoice.date):
        raise ValidationError("تسویه برای این فاکتور یا تاریخ انتخاب‌شده مجاز نیست.")
    direction = data.get("direction")
    if invoice:
        direction = Settlement.Direction.RECEIVE if invoice.kind == InvoiceType.SALE else Settlement.Direction.PAY
    if direction not in Settlement.Direction.values:
        raise ValidationError("جهت تراکنش الزامی است.")
    usd_rate = data.get("usd_rate") if instrument == Instrument.USD else None
    gold_rate = data.get("gold_rate") if instrument == Instrument.GOLD or (invoice and invoice.gold_purity) else None
    unit = data.get("unit") if instrument == Instrument.GOLD else None
    purity_record = data.get("purity") if instrument == Instrument.GOLD else None
    if instrument == Instrument.GOLD and not (unit and unit.active and purity_record and purity_record.active):
        raise ValidationError("در تسویه طلایی، عیار و واحد وزن فعال را انتخاب کنید.")
    if instrument == Instrument.USD and not usd_rate:
        raise ValidationError("ثبت نرخ دلار الزامی است.")
    if invoice and ((instrument == Instrument.GOLD) != bool(invoice.gold_purity)) and not gold_rate:
        raise ValidationError("نرخ هر گرم طلا برای تبدیل بین وجه و طلا الزامی است.")
    purity = purity_record.value if purity_record else None
    grams = grams_from(amount, unit.grams) if unit else None
    if grams is not None and grams <= ZERO:
        raise ValidationError("وزن کمتر از حداقل دقت سیستم است.")
    places = invoice.scale if invoice else shop.money_places
    rounding = invoice.rounding if invoice else shop.rounding
    currency = invoice.currency if invoice else shop.currency
    value = amount if instrument == Instrument.CASH else None
    if usd_rate:
        value = amount * usd_rate
    if grams and gold_rate:
        value = grams * gold_rate
    cash_value = rounded(value, places, rounding) if value is not None else None
    if invoice and invoice.gold_purity:
        applied = convert_weight(grams, purity, invoice.gold_purity) if grams else weight_in(cash_value, gold_rate)
    elif invoice:
        applied = cash_value
    else:
        applied = grams if instrument == Instrument.GOLD else (cash_value if instrument == Instrument.CASH else amount)
    if applied is None or applied <= ZERO:
        raise ValidationError("مقدار تسویه کمتر از دقت ثبت است.")
    if invoice:
        paid = sum((item.applied for item in invoice.settlements.filter(voided_at__isnull=True)), ZERO)
        if applied > invoice.due - paid:
            raise ValidationError("مقدار تسویه از مانده فاکتور بیشتر است؛ مازاد را به‌عنوان دریافت یا پرداخت مستقل ثبت کنید.")
    settlement = Settlement.objects.create(
        token=data["token"], contact=contact, invoice=invoice, date=date, direction=direction, method=method.name,
        instrument=instrument, currency=currency, amount=amount, unit=unit.name if unit else "",
        unit_factor=unit.grams if unit else None,
        grams=grams, purity=purity, usd_rate=usd_rate, gold_rate=gold_rate, cash_value=cash_value,
        applied=applied, notes=data["notes"], created_by=user,
    )
    sign = 1 if direction == Settlement.Direction.RECEIVE else -1
    ledger_instrument = (Instrument.GOLD if invoice.gold_purity else Instrument.CASH) if invoice else instrument
    ledger_purity = invoice.gold_purity if invoice else purity
    if invoice and (ledger_instrument, ledger_purity) != (instrument, purity):
        native_amount = grams if instrument == Instrument.GOLD else (cash_value if instrument == Instrument.CASH else amount)
        Entry.objects.bulk_create([
            Entry(
                settlement=settlement, contact=contact, invoice=invoice, date=date, kind=kind,
                instrument=instrument, purity=purity, currency=currency if instrument == Instrument.CASH else "",
                amount=multiplier * sign * native_amount, created_by=user,
            )
            for kind, multiplier in ((Entry.Kind.SETTLEMENT, -1), (Entry.Kind.EXCHANGE, 1))
        ])
    Entry.objects.create(
        settlement=settlement, contact=contact, invoice=invoice, date=date, kind=Entry.Kind.SETTLEMENT,
        instrument=ledger_instrument, purity=ledger_purity, currency=currency if ledger_instrument == Instrument.CASH else "",
        amount=-sign * applied, notes=data["notes"], created_by=user,
    )
    if grams:
        Movement.objects.create(
            settlement=settlement, invoice=invoice, date=date, kind=Movement.Kind.SETTLEMENT,
            purity=purity, grams=sign * grams, notes=data["notes"], created_by=user,
        )
    audit(user, settlement, "ثبت سند تسویه", method.name)
    return settlement


@transaction.atomic
def reverse_settlement(settlement, user, reason, date=None):
    settlement = Settlement.objects.select_for_update().get(pk=settlement.pk)
    if settlement.voided_at:
        return settlement
    date = max(date or timezone.localdate(), settlement.date)
    reverse_entries(settlement.entries.all(), user, reason, date)
    reverse_movements(settlement.movements.all(), user, reason, date)
    settlement.voided_at = timezone.now()
    settlement.voided_on = date
    settlement.voided_by = user
    settlement.void_reason = reason
    settlement.save(update_fields=["voided_at", "voided_on", "voided_by", "void_reason", "updated_at"])
    audit(user, settlement, "ابطال تسویه", reason)
    return settlement

