from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db import connection
from django.utils import timezone

from stockhold.models import Hold, StockItem
from stockhold.services import (
    HoldClosed,
    OutOfStock,
    add_stock,
    available,
    reserve,
    reserve_cart,
)
from tests.testapp.models import Product, Ticket

pytestmark = pytest.mark.django_db


def make(name="Shoe", stock=5):
    product = Product.objects.create(name=name)
    add_stock(product, stock)
    return product


def numbers(product):
    item = StockItem.objects.get(object_id=str(product.pk))
    return item.on_hand, item.reserved


def expire(hold):
    Hold.objects.filter(pk=hold.pk).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )


def test_reserve_then_confirm():
    shoe = make()
    hold = reserve(shoe, 2)
    assert numbers(shoe) == (5, 2)
    hold.confirm()
    assert numbers(shoe) == (3, 0)
    assert hold.status == "confirmed"


def test_confirm_twice_sells_once():
    shoe = make()
    hold = reserve(shoe, 2)
    hold.confirm()
    Hold.objects.get(pk=hold.pk).confirm()
    assert numbers(shoe) == (3, 0)


def test_release_twice_returns_stock_once():
    shoe = make()
    hold = reserve(shoe, 2)
    hold.release()
    hold.release()
    assert numbers(shoe) == (5, 0)


def test_closed_holds_cannot_change():
    shoe = make()
    paid, cancelled = reserve(shoe), reserve(shoe)
    paid.confirm()
    cancelled.release()
    with pytest.raises(HoldClosed):
        paid.release()
    with pytest.raises(HoldClosed):
        cancelled.confirm()
    assert numbers(shoe) == (4, 0)


def test_out_of_stock_changes_nothing():
    shoe = make(stock=1)
    with pytest.raises(OutOfStock):
        reserve(shoe, 2)
    assert numbers(shoe) == (1, 0)
    assert Hold.objects.count() == 0


def test_untracked_product_is_out_of_stock():
    product = Product.objects.create(name="New")
    assert available(product) == 0
    with pytest.raises(OutOfStock):
        reserve(product)


def test_cart_is_all_or_nothing():
    shoe, hat = make("Shoe", 5), make("Hat", 1)
    with pytest.raises(OutOfStock):
        reserve_cart([(shoe, 1), (hat, 2)])
    assert numbers(shoe) == (5, 0)
    assert numbers(hat) == (1, 0)

    hold = reserve_cart([(shoe, 1), (hat, 1), (shoe, 2)])
    assert numbers(shoe) == (5, 3)
    hold.confirm()
    assert numbers(shoe) == (2, 0)
    assert numbers(hat) == (0, 0)


def test_expired_stock_goes_to_the_next_buyer():
    shoe = make(stock=1)
    old = reserve(shoe)
    assert available(shoe) == 0
    expire(old)
    assert available(shoe) == 1
    reserve(shoe)
    assert numbers(shoe) == (1, 1)
    with pytest.raises(HoldClosed):
        old.confirm()


def test_late_payment_works_while_stock_is_still_held():
    shoe = make(stock=1)
    hold = reserve(shoe)
    expire(hold)
    hold.confirm()
    assert numbers(shoe) == (0, 0)


def test_release_expired_command(capsys):
    shoe = make()
    expire(reserve(shoe, 2))
    active = reserve(shoe, 1)
    call_command("release_expired_holds")
    assert "Released 1" in capsys.readouterr().out
    assert numbers(shoe) == (5, 1)
    active.confirm()


def test_every_change_is_in_the_history():
    shoe = make()
    reserve(shoe, 2).confirm()
    item = StockItem.objects.get()
    rows = item.movements.order_by("id")
    assert [(m.reason, m.on_hand_change, m.reserved_change) for m in rows] == [
        ("stock added", 5, 0),
        ("reserved", 0, 2),
        ("confirmed", -2, -2),
    ]


def test_cannot_remove_reserved_stock():
    shoe = make()
    reserve(shoe, 4)
    with pytest.raises(OutOfStock):
        add_stock(shoe, -2)
    add_stock(shoe, -1)
    assert numbers(shoe) == (4, 4)


def test_works_with_any_model():
    ticket = Ticket.objects.create()
    add_stock(ticket, 1)
    reserve(ticket).confirm()
    assert available(ticket) == 0


@pytest.mark.parametrize("qty", [0, -1])
def test_bad_quantity(qty):
    with pytest.raises(ValueError):
        reserve(make(), qty)


def test_empty_cart_and_bad_minutes():
    with pytest.raises(ValueError):
        reserve_cart([])
    with pytest.raises(ValueError):
        reserve(make(), minutes=0)


def test_admin(admin_client):
    shoe = make()
    hold = reserve(shoe, 4)
    item = StockItem.objects.get()
    url = f"/admin/stockhold/stockitem/{item.pk}/change/"
    form = {"movements-TOTAL_FORMS": 0, "movements-INITIAL_FORMS": 0}

    admin_client.post(url, {"adjust_by": 3, **form})
    assert numbers(shoe) == (8, 4)
    page = admin_client.post(url, {"adjust_by": -5, **form}, follow=True)
    assert b"Stock not changed" in page.content
    assert numbers(shoe) == (8, 4)

    for path in [
        url,
        "/admin/stockhold/stockitem/",
        "/admin/stockhold/stockitem/add/",
        "/admin/stockhold/hold/",
        f"/admin/stockhold/hold/{hold.pk}/change/",
    ]:
        assert admin_client.get(path).status_code == 200


def in_threads(function, count):
    def run(_):
        try:
            return function()
        finally:
            connection.close()

    with ThreadPoolExecutor(count) as pool:
        return list(pool.map(run, range(count)))


@pytest.mark.django_db(transaction=True)
def test_many_buyers_never_oversell():
    shoe = make(stock=5)

    def buy():
        try:
            reserve(shoe)
            return "bought"
        except OutOfStock:
            return "sold out"

    results = in_threads(buy, 20)
    assert results.count("bought") == 5
    assert results.count("sold out") == 15
    assert numbers(shoe) == (5, 5)


@pytest.mark.django_db(transaction=True)
def test_same_payment_message_at_the_same_time():
    shoe = make(stock=5)
    hold = reserve(shoe, 2)
    in_threads(lambda: Hold.objects.get(pk=hold.pk).confirm(), 8)
    assert numbers(shoe) == (3, 0)


@pytest.mark.django_db(transaction=True)
def test_carts_in_opposite_order_do_not_deadlock():
    shoe, hat = make("Shoe", 50), make("Hat", 50)
    carts = [[(shoe, 1), (hat, 1)], [(hat, 1), (shoe, 1)]] * 10
    in_threads(lambda: reserve_cart(carts.pop()), 20)
    assert numbers(shoe) == numbers(hat) == (50, 20)
