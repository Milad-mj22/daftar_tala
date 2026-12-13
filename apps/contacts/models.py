from django.db import models
from apps.core.models import Tracked


class Role(models.TextChoices):
    CUSTOMER = "customer", "مشتری"
    SELLER = "seller", "فروشنده"
    SUPPLIER = "supplier", "تأمین‌کننده"
    COLLEAGUE = "colleague", "همکار"
    PARTNER = "partner", "طرف حساب"


class Contact(Tracked):
    name = models.CharField("نام و نام خانوادگی", max_length=150)
    phone = models.CharField("شماره تماس", max_length=30, blank=True)
    national_id = models.CharField("کد ملی", max_length=10, blank=True)
    address = models.TextField("آدرس", blank=True)
    notes = models.TextField("توضیحات", blank=True)
    roles = models.JSONField("نقش‌ها", default=list)
    active = models.BooleanField("فعال", default=True)

    @property
    def role_names(self):
        return "، ".join(Role(role).label for role in self.roles)

    def __str__(self):
        return self.name

