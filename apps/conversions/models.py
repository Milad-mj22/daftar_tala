from django.db import models
from apps.core.models import ExactDecimal, Tracked


class Conversion(Tracked):
    token = models.UUIDField(unique=True, editable=False)
    batch = models.UUIDField(null=True, db_index=True, editable=False)
    contact = models.ForeignKey("contacts.Contact", null=True, blank=True, on_delete=models.PROTECT)
    invoice = models.ForeignKey("invoices.Invoice", null=True, blank=True, on_delete=models.PROTECT)
    date = models.DateField()
    source = models.PositiveSmallIntegerField()
    target = models.PositiveSmallIntegerField()
    input_weight = ExactDecimal()
    unit = models.CharField(max_length=50)
    unit_factor = ExactDecimal()
    before = ExactDecimal()
    after = ExactDecimal()
    difference = ExactDecimal()
    inventory = models.BooleanField(default=False)
    account = models.SmallIntegerField(default=0)
    notes = models.TextField(blank=True)
    voided_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-date", "-pk"]

