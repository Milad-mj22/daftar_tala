from collections import defaultdict
from django.utils import timezone
from apps.core.money import convert_iranian_currency
from apps.gold.calculations import ZERO, exact_arithmetic
from .models import Entry


@exact_arithmetic
def cash_in_base(entry, base_currency):
    if base_currency and entry.instrument == "cash":
        amount = convert_iranian_currency(entry.amount, entry.currency, base_currency)
        if amount is not None:
            return base_currency, amount
    return entry.currency if entry.instrument == "cash" else "", entry.amount


@exact_arithmetic
def balances(entries, base_currency=None):
    totals = defaultdict(lambda: ZERO)
    for entry in entries:
        currency, amount = cash_in_base(entry, base_currency)
        totals[(entry.instrument, entry.purity, currency)] += amount
    return dict(totals)


@exact_arithmetic
def reverse_entries(entries, user, reason, date=None):
    for entry in entries.filter(reversal_of__isnull=True, reversal__isnull=True):
        Entry.objects.create(
            contact=entry.contact, invoice=entry.invoice, settlement=entry.settlement,
            conversion=entry.conversion, reversal_of=entry, date=max(date or timezone.localdate(), entry.date),
            kind=Entry.Kind.REVERSAL, instrument=entry.instrument, purity=entry.purity, currency=entry.currency,
            amount=-entry.amount, notes=reason, created_by=user,
        )

