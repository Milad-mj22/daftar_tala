from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError
from .models import Shop
from .branding import APP_NAME
from .money import WORDS, market_currency


def workspace(request):
    try:
        shop = Shop.current()
    except (Shop.DoesNotExist, OperationalError, ProgrammingError):
        shop = Shop()
    return {"shop": shop, "app_name": APP_NAME,
            "talasanj_api_enabled": bool(settings.TALASANJ_API_KEY), "money_words_dictionary": WORDS,
            "market_currency": market_currency(shop.currency)}

