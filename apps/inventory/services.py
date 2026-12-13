from collections import defaultdict
from django.utils import timezone
from apps.core.money import convert_iranian_currency
from apps.gold.calculations import ZERO, exact_arithmetic
from .models import Movement, StockQuote


def stock_prices(currency):
    prices = {}
    for quote in StockQuote.objects.all():
        converted = convert_iranian_currency(quote.gram_price, quote.currency, currency)
        if converted is not None:
            prices[quote.purity] = converted
    return prices


@exact_arithmetic
def stock_totals(movements):
    totals = defaultdict(lambda: ZERO)
    for movement in movements:
        totals[movement.purity] += movement.grams
    return dict(totals)


@exact_arithmetic
def reverse_movements(movements, user, reason, date=None):
    for movement in movements.filter(reversal_of__isnull=True, reversal__isnull=True):
        Movement.objects.create(
            invoice=movement.invoice, settlement=movement.settlement, conversion=movement.conversion,
            reversal_of=movement, date=max(date or timezone.localdate(), movement.date), kind=Movement.Kind.REVERSAL,
            purity=movement.purity, grams=-movement.grams, notes=reason, created_by=user,
        )

