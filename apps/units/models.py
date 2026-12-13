from django.db import models
from apps.core.models import ExactDecimal


class Unit(models.Model):
    name = models.CharField("عنوان واحد", max_length=50)
    code = models.SlugField("شناسه واحد", max_length=30, unique=True)
    grams = ExactDecimal("گرم در هر واحد")
    active = models.BooleanField("فعال", default=True)

    def __str__(self):
        return self.name

