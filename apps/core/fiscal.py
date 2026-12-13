from collections import defaultdict
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.core.audit import audit
from apps.core.models import FiscalYear, Shop
from apps.gold.calculations import ZERO, exact_arithmetic, rounded

TRANSFER_CHOICES = (
    ("cash", "مانده ریالی و تومانی طرف حساب‌ها"),
    ("usd", "مانده دلار طرف حساب‌ها"),
    ("gold", "مانده طلایی طرف حساب‌ها به تفکیک عیار"),
    ("stock", "موجودی طلا به تفکیک عیار"),
)


class FiscalYearMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            request.fiscal_year = active_year(request)
        return self.get_response(request)


def active_year(request):
    pk = request.session.get("fiscal_year")
    if pk:
        selected = FiscalYear.objects.filter(pk=pk).first()
        if selected:
            return selected
    today = timezone.localdate()
    current = FiscalYear.objects.filter(starts_on__lte=today).first()
    return current or FiscalYear.objects.last()


def validate_fiscal_write(year, date, *, shop_locked=False):
    if year is None:
        return
    if not shop_locked:
        Shop.objects.select_for_update().get(pk=1)
    if not FiscalYear.objects.get(pk=year.pk).contains(date):
        raise ValidationError("محدوده سال مالی تغییر کرده است. تاریخ سند را بررسی کنید.")


@transaction.atomic
@exact_arithmetic
def create_year(data, user):
    from apps.accounting.models import Entry
    from apps.conversions.models import Conversion
    from apps.inventory.costing import COST_CURRENCY, inventory_costs
    from apps.inventory.models import Movement
    from apps.invoices.models import Invoice
    from apps.settlements.models import Settlement

    Shop.objects.select_for_update().get(pk=1)
    start, end = data["starts_on"], data["ends_on"]
    source, transfers = data["source"], data["transfers"]
    if FiscalYear.objects.filter(starts_on=start).exists():
        raise ValidationError("این تاریخ شروع قبلاً برای سال مالی دیگری ثبت شده است.")
    previous = FiscalYear.objects.filter(starts_on__lt=start).first()
    following = FiscalYear.objects.filter(starts_on__gt=start).last()
    if previous and previous.ends_on is None:
        for model in (Invoice, Settlement, Movement, Entry, Conversion):
            last = previous.scope(model.objects.all()).aggregate(last=Max("date"))["last"]
            if last and last >= start:
                raise ValidationError("در سال مالی قبل، سندی در تاریخ شروع پیشنهادی یا پس از آن ثبت شده است.")
        previous.ends_on = start - timedelta(days=1)
        previous.save(update_fields=["ends_on", "updated_at"])
        audit(user, previous, "تعیین پایان سال مالی", previous.ends_on.isoformat())
    elif previous and start <= previous.ends_on:
        raise ValidationError("تاریخ شروع با سال مالی قبل تداخل دارد.")
    if following:
        if end and end >= following.starts_on:
            raise ValidationError("تاریخ پایان با سال مالی بعد تداخل دارد.")
        end = end or (following.starts_on - timedelta(days=1))
    if source:
        source.refresh_from_db()
        if source.ends_on is None or source.ends_on >= start:
            raise ValidationError("سال مبدأ باید پیش از تاریخ شروع سال جدید پایان یافته باشد.")
    year = FiscalYear.objects.create(
        name=data["name"], starts_on=start, ends_on=end, source=source, transfers=transfers,
        gold_vat_rate=data["gold_vat_rate"], created_by=user,
    )
    if source:
        notes = f"انتقال مانده از سال مالی {source.name}"
        balances = defaultdict(lambda: ZERO)
        for entry in source.scope(Entry.objects.filter(instrument__in=transfers)):
            balances[(entry.contact_id, entry.instrument, entry.purity, entry.currency)] += entry.amount
        Entry.objects.bulk_create([
            Entry(contact_id=contact, instrument=instrument, purity=purity, currency=currency,
                  amount=amount, kind=Entry.Kind.OPENING, date=start, notes=notes, created_by=user)
            for (contact, instrument, purity, currency), amount in balances.items() if amount
        ])
        if "stock" in transfers:
            stock, _ = inventory_costs(source)
            Movement.objects.bulk_create([
                Movement(purity=purity, grams=pool.grams, kind=Movement.Kind.INITIAL,
                         cost_amount=rounded(pool.amount, 12) if pool.amount is not None else None,
                         cost_currency=COST_CURRENCY if pool.amount is not None else "",
                         date=start, notes=notes, created_by=user)
                for purity, pool in stock.items() if pool.grams
            ])
    audit(user, year, "ایجاد سال مالی", year.name)
    return year

