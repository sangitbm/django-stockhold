import uuid

from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Ticket(models.Model):
    """A different model with a UUID key."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)


class LabelledProduct(Product):
    """Used to test an admin page that chooses its own fields."""


class Order(models.Model):
    # This test app has no migrations, so its tables are made before stockhold's.
    hold = models.ForeignKey(
        "stockhold.Hold", on_delete=models.PROTECT, db_constraint=False
    )
