# django-stockhold

Hold stock while a customer pays, so your Django shop never sells the same item twice.

- **No overselling:** the check and the change happen in one database command.
- **Whole-cart holds:** every item is held, or none are.
- **Automatic expiry:** abandoned checkouts give their stock back. No Celery needed.
- **Safe to repeat:** confirming the same payment twice only sells once.
- **Works with your models:** products, variants, tickets, anything.
- **Full history:** see every stock change in the Django admin.

Needs Python 3.10+ and Django 5.2+.

## Install

```bash
pip install django-stockhold
```

```python
# settings.py
INSTALLED_APPS = [
    # ...
    "stockhold",
]
```

```bash
python manage.py migrate
```

## Use it

```python
from stockhold.services import add_stock, available, reserve, reserve_cart

add_stock(shoe, 10)
available(shoe)                                     # 10

hold = reserve(shoe, qty=2, minutes=15)             # one product
hold = reserve_cart([(shoe, 2), (hat, 1)])          # or a whole cart

hold.confirm()                                      # the customer paid
hold.release()                                      # or they cancelled
```

## In a checkout

Your `Order` model keeps the hold, so you can find it when the payment arrives:

```python
class Order(models.Model):
    hold = models.ForeignKey("stockhold.Hold", null=True, on_delete=models.SET_NULL)
```

```python
from stockhold.services import HoldClosed, OutOfStock, reserve_cart


def checkout(request):
    cart = get_cart(request)  # your code: [(product, qty), ...]
    try:
        hold = reserve_cart(cart, minutes=15)
    except OutOfStock as error:
        messages.error(request, str(error))
        return redirect("cart")
    order = Order.objects.create(hold=hold)
    return redirect(payment_url(order))  # your code


def payment_succeeded(order):
    # Call this only after checking with the payment gateway that it is real.
    try:
        order.hold.confirm()
    except HoldClosed:
        refund(order)  # your code: paid too late, and the stock was given back
```

## Expiry

An expired hold is freed when the next customer needs that stock, so you don't have to
run anything. To tidy up on a schedule as well, run:

```bash
python manage.py release_expired_holds
```

A payment that arrives late still works if nobody has taken the stock yet. Otherwise
`confirm()` raises `HoldClosed`, and you should refund the customer.

## Good to know

- Always change stock with `add_stock()` or the admin's "Adjust by" box. Setting
  `on_hand` or `reserved` yourself skips the safety check and the history.
- `add_stock(product, -3, reason="damaged")` removes stock. It can't remove stock that
  is reserved.
- PostgreSQL is recommended for a live shop. SQLite is fine for development.

## Development

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT
