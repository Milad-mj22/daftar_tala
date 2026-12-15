from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
import jdatetime

from apps.accounting.models import Entry
from apps.accounting.services import reverse_entries
from apps.core.audit import audit
from apps.core.fiscal import validate_fiscal_write
from apps.core.money import decimal_text
from apps.core.models import Shop
from apps.gold.calculations import (
    Charge, ZERO, convert_weight, exact_arithmetic, gold_percentage, grams_from, price_line,
    rounded,
)
from apps.inventory.models import Movement
from apps.inventory.services import reverse_movements
from apps.settlements.models import Instrument
from apps.units.models import Unit
from .models import ChargeType, Invoice, InvoiceType, Line, LineCharge


@dataclass
class LineInput:
    data: dict
    charges: list
    automatic_price: bool = False


class InvoiceDraftAlreadyUsed(ValidationError):
    pass


def draft_fingerprint(header, items, user):
    payload = [
        user.pk, header["kind"], header["date"].isoformat(), header["contact"].pk,
        header["gold_purity"].pk if header["gold_purity"] else None, header["notes"],
        header.get("gold_vat", False),
        [[item.data["description"], item.data["item_type"], item.data["unit"].pk, item.data["purity"].pk,
          decimal_text(item.data["weight"]), None if item.automatic_price else decimal_text(item.data["gram_price"]),
          item.data["notes"],
          [[rule["type"].pk, decimal_text(rule["rate"])] for rule in item.charges]] for item in items],
    ]
    return sha256(json.dumps(payload, ensure_ascii=False).encode("utf-8")).hexdigest()


def price_invoice_line(grams, purity, gram_price, charges, places, rounding):
    rules = [Charge(rule["type"].basis, rule["rate"], -1 if rule["type"].subtract else 1,
                    rule["type"].order) for rule in charges if rule["type"].basis != ChargeType.Basis.GOLD]
    return price_line(grams, purity, gram_price, rules, places, rounding)


@exact_arithmetic
def calculate_gold_vat(ordered_charges, amounts, rate, places, rounding):
    eligible = {ChargeType.Category.LABOR, ChargeType.Category.PROFIT, ChargeType.Category.FEE}
    monetary = (item for item in ordered_charges if item["type"].basis != ChargeType.Basis.GOLD)
    taxable = max(ZERO, sum((amount for item, amount in zip(monetary, amounts)
                             if item["type"].category in eligible), ZERO))
    return taxable, rounded(taxable * rate / 100, places, rounding)


@exact_arithmetic
def invoice_summary(invoice, as_of=None):
    weights = defaultdict(lambda: ZERO)
    charges = defaultdict(lambda: ZERO)
    taxable_total = ZERO
    gold_vat_total = ZERO
    lines = list(invoice.lines.prefetch_related("charges"))
    for line in lines:
        weights[line.purity] += line.grams
        for charge in line.charges.all():
            charges[charge.category] += charge.total
            if charge.taxable_amount is not None:
                taxable_total += charge.taxable_amount
                gold_vat_total += charge.total
    reference_base = sum((line.reference_grams for line in lines), ZERO)
    gold_fees = sum((line.gold_fees for line in lines), ZERO)
    paid = sum((settlement.applied for settlement in invoice.settlements.all()
                if (as_of is None or settlement.date <= as_of)
                and (not settlement.voided_at or (as_of and
                     (settlement.voided_on or timezone.localdate(settlement.voided_at)) > as_of))), ZERO)
    voided = invoice.voided_at and (as_of is None or (invoice.voided_on or timezone.localdate(invoice.voided_at)) <= as_of)
    return {
        "lines": lines, "weights": dict(weights), "total_weight": sum(weights.values(), ZERO),
        "charges": dict(charges), "base": sum((line.base for line in lines), ZERO),
        "reference_base": reference_base, "gold_fees": gold_fees, "reference_total": reference_base + gold_fees,
        "taxable_total": taxable_total, "gold_vat_total": gold_vat_total,
        "paid": paid, "remaining": ZERO if voided else invoice.due - paid,
    }


@transaction.atomic
@exact_arithmetic
def issue_invoice(header, items, user, fiscal_year=None):
    shop = Shop.objects.select_for_update().get(pk=1)
    if not items:
        raise ValidationError("فاکتور باید حداقل یک ردیف کالا داشته باشد.")
    fingerprint = draft_fingerprint(header, items, user)
    existing = Invoice.objects.filter(token=header["token"]).first()
    if existing:
        if existing.request_fingerprint == fingerprint:
            return existing
        raise InvoiceDraftAlreadyUsed("این فرم قبلاً برای فاکتور دیگری استفاده شده است. اطلاعات فعلی حفظ شد؛ برای ثبت فاکتور جدید دوباره ثبت را بزنید.")
    date = header["date"]
    validate_fiscal_write(fiscal_year, date, shop_locked=True)
    kind = header["kind"]
    contact = header["contact"]
    if not contact.active:
        raise ValidationError("طرف حساب غیرفعال است.")
    target = header["gold_purity"]
    purity = target.value if target else None
    vat_rate = header.get("gold_vat_rate")
    if header.get("gold_vat") and (vat_rate is None or kind != InvoiceType.SALE or purity):
        raise ValidationError("برای ارزش افزوده مصنوعات طلا، فاکتور فروش با تعهد پولی و نرخ تنظیم‌شده لازم است.")
    sequence = shop.next_number
    prefix = "F" if kind == InvoiceType.SALE else "K"
    number = shop.number_template.format(prefix=prefix, year=jdatetime.date.fromgregorian(date=date).year, seq=sequence)
    if Invoice.objects.filter(number=number).exists():
        raise ValidationError("شماره فاکتور تکراری است. قالب شماره‌گذاری را بررسی کنید.")
    shop.next_number += 1
    shop.save(update_fields=["next_number"])
    invoice = Invoice.objects.create(
        number=number, token=header["token"], request_fingerprint=fingerprint,
        date=date, kind=kind, contact=contact, notes=header["notes"],
        contact_snapshot={key: getattr(contact, key) for key in ("name", "phone", "address", "national_id")},
        shop_snapshot={
            "name": shop.name, "phone": shop.phone, "address": shop.address,
            "logo": shop.logo.name if shop.logo else "",
        },
        total=ZERO, due=ZERO, gold_purity=purity, scale=shop.money_places, rounding=shop.rounding,
        gold_vat_rate=vat_rate,
        currency=shop.currency, created_by=user,
    )
    direction = 1 if kind == InvoiceType.SALE else -1
    weighted_purity = ZERO
    reference_base = ZERO
    gold_fees = ZERO
    factors = {unit.code: unit.grams for unit in Unit.objects.filter(code__in=["mithqal", "sot"])}
    for position, item in enumerate(items, start=1):
        data = item.data
        unit = data["unit"]
        line_purity = data["purity"].value
        if not unit.active or not data["purity"].active:
            raise ValidationError(f"واحد یا عیار ردیف {position} غیرفعال است.")
        grams = grams_from(data["weight"], unit.grams)
        if grams <= ZERO:
            raise ValidationError(f"وزن ردیف {position} کمتر از حداقل دقت سیستم است.")
        charges = sorted(item.charges, key=lambda charge: charge["type"].order)
        base, amounts, total = price_invoice_line(grams, line_purity, data["gram_price"], charges,
                                                   invoice.scale, invoice.rounding)
        if vat_rate is not None:
            if any(rule["type"].category == ChargeType.Category.TAX for rule in charges):
                raise ValidationError(f"در ردیف {position} مالیات دستی را بردارید تا ارزش افزوده دوباره محاسبه نشود.")
            taxable, vat = calculate_gold_vat(charges, amounts, vat_rate, invoice.scale, invoice.rounding)
            total += vat
        if total < ZERO:
            raise ValidationError(f"مبلغ نهایی ردیف {position} منفی است.")
        line = Line.objects.create(
            invoice=invoice, position=position, description=data["description"], item_type=data["item_type"],
            input_weight=data["weight"], unit=unit.name, unit_factor=unit.grams,
            mithqal_factor=factors["mithqal"], sot_factor=factors["sot"], grams=grams,
            purity=line_purity, gram_price=data["gram_price"], base=base, total=total, notes=data["notes"],
        )
        equivalents = line.reference_grams
        line_fees = ZERO
        money_amounts = iter(amounts)
        line_charges = []
        for rule in charges:
            charge_type, rate = rule["type"], rule["rate"]
            if charge_type.basis == ChargeType.Basis.GOLD:
                if not purity:
                    raise ValidationError("برای افزودن درصد طلایی، عیار تعهد طلایی فاکتور را انتخاب کنید.")
                gold_amount = gold_percentage(equivalents, -rate if charge_type.subtract else rate)
                money_amount = ZERO
                line_fees += gold_amount
            else:
                gold_amount = ZERO
                money_amount = next(money_amounts)
            line_charges.append(LineCharge(
                line=line, label=charge_type.name, basis=charge_type.basis, rate=rate,
                total=money_amount, gold_grams=gold_amount, category=charge_type.category, order=charge_type.order,
            ))
        if equivalents + line_fees < ZERO:
            raise ValidationError(f"وزن نهایی طلای ردیف {position} منفی است.")
        if vat_rate is not None:
            line_charges.append(LineCharge(
                line=line, label="ارزش افزوده مصنوعات طلا", basis="gold_vat", category=ChargeType.Category.TAX,
                rate=vat_rate, total=vat, taxable_amount=taxable, order=65535,
            ))
        LineCharge.objects.bulk_create(line_charges)
        Movement.objects.create(invoice=invoice, invoice_line=line, date=date, kind=Movement.Kind.INVOICE, purity=line_purity,
                                grams=-direction * grams, notes=line.description, created_by=user)
        invoice.total += total
        weighted_purity += grams * line_purity
        reference_base += equivalents
        gold_fees += line_fees
    if purity == invoice.reference_purity:
        invoice.due = reference_base + gold_fees
    elif purity:
        invoice.due = convert_weight(weighted_purity + gold_fees * invoice.reference_purity, 1, purity)
    else:
        invoice.due = invoice.total
    invoice.save(update_fields=["total", "due", "updated_at"])
    Entry.objects.create(
        invoice=invoice, contact=contact, date=date, kind=Entry.Kind.INVOICE,
        instrument=Instrument.GOLD if purity else Instrument.CASH, purity=purity,
        currency="" if purity else invoice.currency,
        amount=direction * invoice.due, created_by=user,
    )
    audit(user, invoice, "صدور فاکتور", invoice.number)
    return invoice


@transaction.atomic
def void_invoice(invoice, user, reason, date=None):
    from apps.conversions.services import reverse_linked_conversions
    from apps.settlements.services import reverse_settlement

    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.voided_at:
        return invoice
    date = max(date or timezone.localdate(), invoice.date)
    for settlement in invoice.settlements.filter(voided_at__isnull=True):
        reverse_settlement(settlement, user, reason, date)
    reverse_linked_conversions(invoice, user, reason, date)
    reverse_entries(invoice.entries.filter(settlement__isnull=True, conversion__isnull=True), user, reason, date)
    reverse_movements(invoice.movements.filter(settlement__isnull=True, conversion__isnull=True), user, reason, date)
    invoice.voided_at = timezone.now()
    invoice.voided_on = date
    invoice.voided_by = user
    invoice.void_reason = reason
    invoice.save(update_fields=["voided_at", "voided_on", "voided_by", "void_reason", "updated_at"])
    audit(user, invoice, "ابطال فاکتور", reason)
    return invoice

