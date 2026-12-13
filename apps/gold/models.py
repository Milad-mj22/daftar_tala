from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator


class Purity(models.Model):
    title = models.CharField("عنوان عیار", max_length=80)
    value = models.PositiveSmallIntegerField("مقدار عیار", unique=True,
                                              validators=[MinValueValidator(1), MaxValueValidator(1000)])
    notes = models.TextField("توضیحات", blank=True)
    active = models.BooleanField("فعال", default=True)

    class Meta:
        ordering = ["value"]

    def __str__(self):
        return f"{self.title} · {self.value}"


class MarketSnapshot(models.Model):
    gram_price = models.PositiveBigIntegerField(null=True)
    mithqal_price = models.PositiveBigIntegerField(null=True)
    source_updated_at = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(null=True)
    last_error = models.CharField(max_length=24, blank=True)

