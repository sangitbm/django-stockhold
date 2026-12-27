from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.db.models import F, Q

class StockItem(models.Model):
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=64)
    product = GenericForeignKey("content_type", "object_id")

    on_hand = models.PositiveIntegerField(default=0)
    reserved = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["content_type", "object_id"],
                name="stockhold_one_item_per_product",
            ),
            models.CheckConstraint(
                condition=Q(reserved__lte=F("on_hand")),
                name="stockhold_reserved_lte_on_hand",
            ),
        ]

    @property
    def available(self):
        return self.on_hand - self.reserved

    def __str__(self):
        return str(self.product)


class Holder(models.Model):
    """The customer behind a hold. Used to limit how much one customer can hold."""

    key = models.CharField(max_length=150, unique=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.key


class Hold(models.Model):
    """Stock set aside for one checkout. It can cover several products."""

    class Status(models.TextChoices):
        PENDING = "pending"
        CONFIRMED = "confirmed"
        RELEASED = "released"
        EXPIRED = "expired"

    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    holder = models.ForeignKey(
        Holder, related_name="holds", null=True, blank=True, on_delete=models.SET_NULL
    )
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "expires_at"], name="stockhold_status_expiry"),
        ]

    def __str__(self):
        return f"Hold {self.pk} ({self.status})"

    def confirm(self):
        """The customer paid."""
        from . import services

        services.confirm(self)

    def release(self):
        """The customer cancelled, or the payment failed."""
        from . import services

        services.release(self)

    def extend(self, minutes):
        """Give the customer more time."""
        from . import services

        services.extend(self, minutes)


class HoldLine(models.Model):
    """One product inside a hold."""

    hold = models.ForeignKey(Hold, related_name="lines", on_delete=models.CASCADE)
    item = models.ForeignKey(
        StockItem, related_name="hold_lines", on_delete=models.PROTECT
    )
    quantity = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.quantity} x {self.item}"


class StockMovement(models.Model):
    """History: one row for every stock change."""

    item = models.ForeignKey(
        StockItem, related_name="movements", on_delete=models.CASCADE
    )
    hold = models.ForeignKey(
        Hold, related_name="movements", null=True, blank=True, on_delete=models.SET_NULL
    )
    reason = models.CharField(max_length=100)
    on_hand_change = models.IntegerField(default=0)
    reserved_change = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.item}: {self.reason}"
