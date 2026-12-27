"""The functions a shop calls. Every stock change goes through _change()."""

import logging
from datetime import timedelta

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from django.db.models import F, Sum
from django.utils import timezone

from .models import Hold, HoldLine, StockItem, StockMovement

logger = logging.getLogger("stockhold")


class OutOfStock(Exception):
    """There is not enough free stock."""


class HoldClosed(Exception):
    """The hold has already ended in a different way."""


def _check_product(product):
    if not isinstance(product, models.Model):
        raise TypeError(
            f"Expected an object from your database, but got {product!r}. "
            "Get it first, for example: product = Product.objects.get(id=1)"
        )
    if product.pk is None:
        raise ValueError(
            "This object isn't saved yet. Call .save() before using it with stockhold"
        )


def _check_qty(qty):
    if not isinstance(qty, int) or isinstance(qty, bool):
        raise TypeError(
            f"qty must be a whole number, but got {qty!r}. "
            "If it comes from a form, use int(...)"
        )


def _items_for(product):
    _check_product(product)
    return StockItem.objects.filter(
        content_type=ContentType.objects.get_for_model(product),
        object_id=str(product.pk),
    )


def _change(item, reason, *, on_hand=0, reserved=0, hold=None):
    """Check and change the stock in one database command, then record it."""
    rows = StockItem.objects.filter(pk=item.pk)
    needed = reserved - on_hand
    if needed > 0:
        rows = rows.filter(on_hand__gte=F("reserved") + needed)

    updated = rows.update(
        on_hand=F("on_hand") + on_hand, reserved=F("reserved") + reserved
    )
    if updated == 0:
        raise OutOfStock(f"Not enough stock for {item}")

    StockMovement.objects.create(
        item=item,
        hold=hold,
        reason=reason,
        on_hand_change=on_hand,
        reserved_change=reserved,
    )


def adjust(item, qty, reason="adjusted"):
    """Change a StockItem's on-hand number. Use a negative qty to remove stock."""
    _check_qty(qty)
    if qty == 0:
        raise ValueError("qty must not be 0")
    with transaction.atomic():
        _change(item, reason, on_hand=qty)
    item.refresh_from_db()
    return item


def add_stock(product, qty, reason="stock added"):
    """Add stock for a product, and start tracking it if it is new."""
    _check_qty(qty)
    if qty == 0:
        raise ValueError("qty must not be 0")
    _items_for(product)  # checks that the product is saved
    with transaction.atomic():
        item, _ = StockItem.objects.get_or_create(
            content_type=ContentType.objects.get_for_model(product),
            object_id=str(product.pk),
        )
        return adjust(item, qty, reason)


def add_seats(seats):
    """Put seats on sale, with a stock of 1 each. Returns how many were new.

    Safe to run again: seats that are already tracked are left alone, even when sold.
    """
    seats, content_type = _same_model(seats)
    if not seats:
        return 0
    ids = {str(seat.pk) for seat in seats}
    known = StockItem.objects.filter(content_type=content_type, object_id__in=ids)
    missing = ids - set(known.values_list("object_id", flat=True))

    movements = []
    with transaction.atomic():
        for object_id in sorted(missing):
            item, created = StockItem.objects.get_or_create(
                content_type=content_type,
                object_id=object_id,
                defaults={"on_hand": 1},
            )
            if created:
                movements.append(
                    StockMovement(item=item, reason="seat added", on_hand_change=1)
                )
        StockMovement.objects.bulk_create(movements)
    return len(movements)


def _same_model(products):
    """Return the products as a list, with the content type they all share."""
    products = list(products)
    for product in products:
        _check_product(product)
    types = {ContentType.objects.get_for_model(product) for product in products}
    if len(types) > 1:
        raise ValueError("All the products must be from the same model")
    return products, types.pop() if types else None


def available_many(products):
    """Like available(), for many products of one model: {product.pk: number}."""
    products, content_type = _same_model(products)
    if not products:
        return {}
    items = StockItem.objects.filter(
        content_type=content_type,
        object_id__in={str(product.pk) for product in products},
    )
    expired = dict(
        HoldLine.objects.filter(
            item__in=items,
            hold__status=Hold.Status.PENDING,
            hold__expires_at__lte=timezone.now(),
        )
        .values_list("item")
        .annotate(total=Sum("quantity"))
    )
    free = {
        item.object_id: item.available + expired.get(item.pk, 0) for item in items
    }
    return {product.pk: free.get(str(product.pk), 0) for product in products}


def available(product):
    """How many can be bought now. Holds past their time are not counted."""
    item = _items_for(product).first()
    if item is None:
        return 0
    expired = HoldLine.objects.filter(
        item=item,
        hold__status=Hold.Status.PENDING,
        hold__expires_at__lte=timezone.now(),
    ).aggregate(total=Sum("quantity"))["total"]
    return item.available + (expired or 0)


def reserve(product, qty=1, minutes=15):
    """Hold one product."""
    return reserve_cart([(product, qty)], minutes=minutes)


def reserve_cart(lines, minutes=15):
    """Hold a whole cart. All of it is held, or none.

    Use [(product, qty), ...], or just [seat, seat] for one of each.
    """
    if minutes <= 0:
        raise ValueError("minutes must be more than 0")

    wanted = {}
    for line in lines:
        if isinstance(line, models.Model):
            product, qty = line, 1
        else:
            try:
                product, qty = line
            except (TypeError, ValueError):
                raise TypeError(
                    f"Each cart line must be (product, qty), but got {line!r}"
                ) from None
        _check_qty(qty)
        if qty < 1:
            raise ValueError("qty must be at least 1")
        item = _items_for(product).first()
        if item is None:
            logger.warning(
                "%r has never had stock added. Use add_stock(product, qty) first.",
                product,
            )
            raise OutOfStock(f"Not enough stock for {product}")
        wanted[item.pk] = (item, wanted.get(item.pk, (item, 0))[1] + qty)
    if not wanted:
        raise ValueError("The cart is empty")

    # Always the same order, so two carts can't block each other forever.
    ordered = [wanted[pk] for pk in sorted(wanted)]

    try:
        return _create_hold(ordered, minutes)
    except OutOfStock:
        # Abandoned checkouts may be keeping the stock. Free them and retry.
        if release_expired(items=[item for item, _ in ordered]) == 0:
            raise
        return _create_hold(ordered, minutes)


def _create_hold(ordered, minutes):
    with transaction.atomic():
        hold = Hold.objects.create(
            expires_at=timezone.now() + timedelta(minutes=minutes)
        )
        for item, qty in ordered:
            _change(item, "reserved", reserved=qty, hold=hold)
            HoldLine.objects.create(hold=hold, item=item, quantity=qty)
    return hold


def _finish(hold, status):
    """Move a pending hold to its final status. Only one caller can win."""
    pending = Hold.objects.filter(pk=hold.pk, status=Hold.Status.PENDING)
    if status == Hold.Status.EXPIRED:
        # The customer may have been given more time a moment ago.
        pending = pending.filter(expires_at__lte=timezone.now())

    with transaction.atomic():
        won = pending.update(status=status)
        if won:
            for line in hold.lines.select_related("item").order_by("item_id"):
                sold = line.quantity if status == Hold.Status.CONFIRMED else 0
                _change(
                    line.item,
                    str(status),
                    on_hand=-sold,
                    reserved=-line.quantity,
                    hold=hold,
                )
    hold.refresh_from_db(fields=["status"])
    return bool(won)


def confirm(hold):
    """The customer paid. Safe to call again for the same payment."""
    if not _finish(hold, Hold.Status.CONFIRMED):
        if hold.status != Hold.Status.CONFIRMED:
            raise HoldClosed(f"Can't confirm: this hold is already {hold.status}")


def release(hold):
    """Give the stock back. Safe to call again."""
    if not _finish(hold, Hold.Status.RELEASED):
        if hold.status == Hold.Status.CONFIRMED:
            raise HoldClosed("Can't release: this hold is already confirmed")


def extend(hold, minutes):
    """Give the customer more time. The hold must still be active."""
    if minutes <= 0:
        raise ValueError("minutes must be more than 0")
    updated = Hold.objects.filter(
        pk=hold.pk, status=Hold.Status.PENDING, expires_at__gt=timezone.now()
    ).update(expires_at=F("expires_at") + timedelta(minutes=minutes))
    hold.refresh_from_db(fields=["status", "expires_at"])
    if updated == 0:
        raise HoldClosed("Can't add time: this hold has already ended")


def release_expired(items=None):
    """Free holds that ran out of time. Returns how many were freed."""
    holds = Hold.objects.filter(
        status=Hold.Status.PENDING, expires_at__lte=timezone.now()
    )
    if items is not None:
        holds = holds.filter(lines__item__in=items).distinct()
    return sum(_finish(hold, Hold.Status.EXPIRED) for hold in list(holds))
