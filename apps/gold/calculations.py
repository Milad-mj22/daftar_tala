from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext
from functools import wraps

ZERO = Decimal(0)
WEIGHT_STEP = Decimal("0.000000000001")
INVOICE_REFERENCE_PURITY = 750
ROUNDING = {"half_up": ROUND_HALF_UP, "half_even": ROUND_HALF_EVEN, "down": ROUND_DOWN}


def exact_arithmetic(function):
    @wraps(function)
    def calculate(*args, **kwargs):
        with localcontext() as context:
            context.prec = 60
            return function(*args, **kwargs)
    return calculate


def rounded(value, places, method="half_up"):
    with localcontext() as context:
        context.prec = 60
        return value.quantize(Decimal(1).scaleb(-places), rounding=ROUNDING[method])


def grams_from(weight, grams_per_unit):
    with localcontext() as context:
        context.prec = 60
        return (weight * grams_per_unit).quantize(WEIGHT_STEP, rounding=ROUND_HALF_UP)


def weight_in(grams, grams_per_unit):
    with localcontext() as context:
        context.prec = 60
        return (grams / grams_per_unit).quantize(WEIGHT_STEP, rounding=ROUND_HALF_UP)


def convert_weight(grams, source, target):
    with localcontext() as context:
        context.prec = 60
        return (grams * Decimal(source) / Decimal(target)).quantize(WEIGHT_STEP, rounding=ROUND_HALF_UP)


@exact_arithmetic
def gold_percentage(equivalent_grams, rate):
    return (equivalent_grams * rate / 100).quantize(WEIGHT_STEP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Charge:
    basis: str
    rate: Decimal
    sign: int
    order: int


def price_line(grams, purity, gram_price, charges, places, rounding):
    with localcontext() as context:
        context.prec = 60
        base = rounded(grams * gram_price, places, rounding)
        pure_value = grams * Decimal(purity) / 1000 * gram_price
        total = base
        amounts = []
        for charge in sorted(charges, key=lambda charge: charge.order):
            basis = {
                "base": base, "pure": pure_value, "weight": grams, "rate": gram_price,
                "running": total, "fixed": Decimal(1),
            }[charge.basis]
            divisor = 100 if charge.basis in {"base", "pure", "rate", "running"} else 1
            amount = rounded(charge.sign * basis * charge.rate / divisor, places, rounding)
            amounts.append(amount)
            total += amount
        return base, amounts, total

