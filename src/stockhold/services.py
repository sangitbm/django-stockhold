"""The functions a shop calls. Every stock change goes through _change()."""

import logging
from datetime import timedelta

from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, connections, models, transaction
from django.db.models import (
    F,
    Func,
    OuterRef,
    ProtectedError,
    RestrictedError,
    Subquery,
    Sum,
)
from django.db.models.functions import Cast, Coalesce, Concat, Substr
from django.utils import timezone

from .models import Hold, Holder, HoldLine, StockItem, StockMovement

logger = logging.getLogger("stockhold")

# Bigger numbers don't fit in the database, and would crash with a database error.
MAX_QTY = 1_000_000_000


class OutOfStock(Exception):
    """There is not enough free stock."""


class LimitReached(Exception):
    """This customer already has too much on hold."""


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


def _check_adjustment(qty):
    _check_qty(qty)
    if qty == 0:
        raise ValueError("qty must not be 0")
    if abs(qty) > MAX_QTY:
        raise ValueError(f"qty must not be more than {MAX_QTY:,}")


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
    _check_adjustment(qty)
    with transaction.atomic():
        _change(item, reason, on_hand=qty)
    item.refresh_from_db()
    return item


def add_stock(product, qty, reason="stock added"):
    """Add stock for a product, and start tracking it if it is new."""
    _check_adjustment(qty)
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


def with_stock(products):
    """Add product.stock_left to a queryset, so it can be filtered and sorted."""
    if isinstance(products, type) and issubclass(products, models.Model):
        products = products._default_manager
    if not isinstance(products, (models.Manager, models.QuerySet)):
        raise TypeError(
            f"Expected a model or a queryset, but got {products!r}. "
            "For example: with_stock(Product)"
        )
    products = products.all()

    expired = (
        HoldLine.objects.filter(
            item=OuterRef("pk"),
            hold__status=Hold.Status.PENDING,
            hold__expires_at__lte=timezone.now(),
        )
        .order_by()
        .values("item")
        .annotate(total=Sum("quantity"))
        .values("total")
    )
    stock = (
        StockItem.objects.filter(
            content_type=ContentType.objects.get_for_model(products.model),
            object_id=_pk_as_text(products),
        )
        .annotate(
            left=F("on_hand") - F("reserved") + Coalesce(Subquery(expired), 0)
        )
        .values("left")
    )
    return products.annotate(
        stock_left=Coalesce(Subquery(stock, output_field=models.IntegerField()), 0)
    )


def _pk_as_text(products):
    """The product's key, written the same way as StockItem.object_id."""
    pk = products.model._meta.pk
    while pk.remote_field:
        pk = pk.target_field
    connection = connections[products.db]
    if connection.vendor == "mysql":
        # A plain CAST has its own collation here. That can stop MySQL from using
        # the index, or raise "Illegal mix of collations". CONCAT avoids both.
        text = Func(
            OuterRef("pk"), function="CONCAT", output_field=models.CharField()
        )
    else:
        text = Cast(OuterRef("pk"), models.CharField(max_length=64))
    if (
        isinstance(pk, models.UUIDField)
        and not connection.features.has_native_uuid_field
    ):
        # Stored as 32 characters here, but object_id has the usual dashes.
        parts = [Substr(text, *part) for part in [(1, 8), (9, 4), (13, 4), (17, 4)]]
        dash = models.Value("-")
        dashed = [piece for part in parts for piece in (part, dash)]
        text = Concat(*dashed, Substr(text, 21, 12), output_field=models.CharField())
    return text


def in_stock(products):
    """Only the products that can be bought now: in_stock(Product)"""
    return with_stock(products).filter(stock_left__gt=0)


def _customer_key(customer):
    if isinstance(customer, models.Model) and customer.pk is not None:
        return f"{customer._meta.label_lower}:{customer.pk}"
    if isinstance(customer, str) and 0 < len(customer) <= 145:
        # The prefix stops a guest from typing "auth.user:5" to act as user 5.
        return f"text:{customer}"
    raise TypeError(
        f"customer must be a logged-in user, or a text such as a phone number, "
        f"but got {customer!r}. Ask the customer to log in first"
    )


def reserve(product, qty=1, minutes=15, *, customer=None, max_held=None):
    """Hold one product."""
    return reserve_cart(
        [(product, qty)], minutes=minutes, customer=customer, max_held=max_held
    )


def reserve_cart(lines, minutes=15, *, customer=None, max_held=None):
    """Hold a whole cart. All of it is held, or none.

    Use [(product, qty), ...], or just [seat, seat] for one of each.
    With max_held=4, the customer can't have more than 4 unpaid items on hold.
    """
    if minutes <= 0:
        raise ValueError("minutes must be more than 0")
    if max_held is not None:
        _check_qty(max_held)
        if customer is None:
            raise ValueError("max_held needs a customer, such as customer=request.user")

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
        qty += wanted.get(item.pk, (item, 0))[1]
        if qty > MAX_QTY:
            raise OutOfStock(f"Not enough stock for {product}")
        wanted[item.pk] = (item, qty)
    if not wanted:
        raise ValueError("The cart is empty")

    # Always the same order, so two carts can't block each other forever.
    ordered = [wanted[pk] for pk in sorted(wanted)]

    holder = None
    if customer is not None:
        holder, _ = Holder.objects.get_or_create(key=_customer_key(customer))

    try:
        return _create_hold(ordered, minutes, holder, max_held)
    except OutOfStock:
        # Abandoned checkouts may be keeping the stock. Free them and retry.
        if release_expired(items=[item for item, _ in ordered]) == 0:
            raise
        return _create_hold(ordered, minutes, holder, max_held)


def _create_hold(ordered, minutes, holder, max_held):
    with transaction.atomic():
        if holder is not None:
            # This update makes the customer's other requests wait until we are done.
            # Without it, many requests at once could all pass the limit check.
            Holder.objects.filter(pk=holder.pk).update(updated_at=timezone.now())
        if max_held is not None:
            _check_limit(holder, sum(qty for _, qty in ordered), max_held)
        hold = Hold.objects.create(
            holder=holder, expires_at=timezone.now() + timedelta(minutes=minutes)
        )
        for item, qty in ordered:
            _change(item, "reserved", reserved=qty, hold=hold)
            HoldLine.objects.create(hold=hold, item=item, quantity=qty)
    return hold


def _check_limit(holder, wanted, max_held):
    held = HoldLine.objects.filter(
        hold__holder=holder,
        hold__status=Hold.Status.PENDING,
        hold__expires_at__gt=timezone.now(),
    ).aggregate(total=Sum("quantity"))["total"]
    if (held or 0) + wanted > max_held:
        raise LimitReached(f"You can hold up to {max_held} at a time")


def release_held(customer):
    """Free everything this customer hasn't paid for. Returns how many holds."""
    holds = Hold.objects.filter(
        holder__key=_customer_key(customer), status=Hold.Status.PENDING
    )
    return sum(_finish(hold, Hold.Status.RELEASED) for hold in list(holds))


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


def delete_old_holds(days=90):
    """Delete unpaid holds that ended long ago, with their history.

    Paid holds are kept, and so are holds that one of your own models protects.
    Customers with no holds left are deleted too, as their key may be a phone number.
    """
    if days < 1:
        raise ValueError("days must be at least 1")
    old = Hold.objects.filter(
        status__in=[Hold.Status.RELEASED, Hold.Status.EXPIRED],
        expires_at__lt=timezone.now() - timedelta(days=days),
    )
    ids = list(old.values_list("pk", flat=True))
    deleted = 0
    for start in range(0, len(ids), 500):
        batch = ids[start : start + 500]
        if _delete_holds(batch):
            deleted += len(batch)
        else:
            deleted += sum(_delete_holds([pk]) for pk in batch)

    try:
        with transaction.atomic():
            Holder.objects.filter(
                holds=None, updated_at__lt=timezone.now() - timedelta(days=days)
            ).delete()
    except IntegrityError:
        pass  # one of them came back just now, so leave it for the next time
    return deleted


def _delete_holds(ids):
    try:
        with transaction.atomic():
            StockMovement.objects.filter(hold__in=ids).delete()
            Hold.objects.filter(pk__in=ids).delete()
    except (ProtectedError, RestrictedError):
        return False
    return True
