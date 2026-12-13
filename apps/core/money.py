from dataclasses import dataclass
from decimal import Decimal

from apps.gold.calculations import exact_arithmetic, rounded

IRANIAN_CURRENCY_RATES = {"ریال": Decimal(1), "تومان": Decimal(10)}


@exact_arithmetic
def convert_iranian_currency(value, source, target):
    if value is None:
        return None
    if source == target:
        return value
    if source in IRANIAN_CURRENCY_RATES and target in IRANIAN_CURRENCY_RATES:
        return value * IRANIAN_CURRENCY_RATES[source] / IRANIAN_CURRENCY_RATES[target]
    return None


def market_currency(currency):
    return currency if currency in IRANIAN_CURRENCY_RATES else "تومان"

WORDS = {
    "small": ("صفر", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه", "ده", "یازده",
              "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"),
    "tens": ("", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"),
    "hundreds": ("", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"),
    "scales": ("", "هزار", "میلیون", "میلیارد", "تریلیون", "کوادریلیون", "کوینتیلیون",
               "سکستیلیون", "سپتیلیون", "اکتیلیون", "نونیلیون", "دسیلیون", "آندسیلیون"),
}
PERSIAN_DIGITS = str.maketrans("0123456789.", "۰۱۲۳۴۵۶۷۸۹٫")


def decimal_text(value):
    text = format(Decimal(value), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def grouped_money(value):
    whole, dot, fraction = decimal_text(value).partition(".")
    digits = whole.lstrip("-")
    grouped = f"{int(digits):,}"
    return (("-" if whole.startswith("-") else "") + grouped + dot + fraction).translate(PERSIAN_DIGITS)


def money_words(value):
    text = decimal_text(value)
    negative = text.startswith("-")
    whole, _, fraction = text.lstrip("-").partition(".")
    parts = []
    end = len(whole)
    for position in range((end + 2) // 3):
        start = max(0, end - 3)
        group = int(whole[start:end])
        end = start
        if not group:
            continue
        hundreds, remainder = divmod(group, 100)
        subparts = [WORDS["hundreds"][hundreds]]
        if remainder < 20:
            subparts.append(WORDS["small"][remainder] if remainder else "")
        else:
            tens, units = divmod(remainder, 10)
            subparts.extend((WORDS["tens"][tens], WORDS["small"][units] if units else ""))
        scale = WORDS["scales"][position] if position < len(WORDS["scales"]) else f"ضرب در ده به توان {position * 3}"
        parts.append((" و ".join(filter(None, subparts)) + " " + scale).strip())
    result = " و ".join(reversed(parts)) or WORDS["small"][0]
    if fraction:
        result += " ممیز " + " ".join(WORDS["small"][int(digit)] for digit in fraction)
    return ("منفی " if negative else "") + result


@dataclass(frozen=True)
class Money:
    value: Decimal | None
    currency: str

    @property
    def words(self):
        return f"{money_words(self.value)} {self.currency}".strip() if self.value is not None else ""


def money_amount(value, shop):
    return rounded(value, shop.money_places, shop.rounding) if value is not None else None

