# django-stockhold

[![PyPI](https://img.shields.io/pypi/v/django-stockhold)](https://pypi.org/project/django-stockhold/)
[![Tests](https://github.com/sangitbm/django-stockhold/actions/workflows/tests.yml/badge.svg)](https://github.com/sangitbm/django-stockhold/actions/workflows/tests.yml)
[![Python versions](https://img.shields.io/badge/python-3.10%2B-blue)](https://pypi.org/project/django-stockhold/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/sangitbm/django-stockhold/blob/main/LICENSE)

Hold stock while a customer pays, so your Django shop never sells the same item twice.

```python
hold = reserve(product, qty=2, minutes=15)  # the customer starts to pay
hold.confirm()                              # they paid: the stock is sold
hold.release()                              # or they cancelled: the stock goes back
```

## Why you need it

Many shops start with this code:

```python
if product.stock >= qty:
    product.stock -= qty
    product.save()
```

When two customers buy the last item at the same moment, both pass the check and both
pay. You then have to refund one of them. django-stockhold checks and changes the stock
in one database command, so only one customer can get the last item.

## Features

- **No overselling**, even when many customers check out at once.
- **Whole-cart holds:** every item is held, or none are.
- **Automatic expiry:** abandoned checkouts give their stock back. No Celery needed.
- **Safe to repeat:** confirming the same hold twice only sells the stock once.
- **Works with your models:** products, variants, tickets, anything.
- **Made for seats too:** check a whole cinema or bus seat map in 2 queries.
- **Fair:** limit how much one customer can hold without paying.
- **Easy to list:** show, filter and sort products by what is in stock.
- **Full history:** see every stock change in the Django admin.

## Install

Needs Python 3.10+ and Django 5.2+. Tested on PostgreSQL, MySQL, MariaDB and SQLite.

```bash
pip install django-stockhold
```

Add it to your settings:

```python
INSTALLED_APPS = [
    # ...
    "stockhold",
]
```

Create its tables:

```bash
python manage.py migrate
```

## Quick start

Use any product from your own shop. You don't need to change your product model.

```python
from shop.models import Product  # your own model
from stockhold import OutOfStock, add_stock, available, reserve, reserve_cart

product = Product.objects.get(id=1)
other_product = Product.objects.get(id=2)

add_stock(product, 10)
add_stock(other_product, 5)
available(product)                                       # 10

hold = reserve(product, qty=2)                           # held for 15 minutes
available(product)                                       # 8
hold.confirm()                                           # sold

hold = reserve_cart([(product, 1), (other_product, 2)])  # a whole cart
hold.release()                                           # cancelled, everything goes back

try:
    reserve(product, qty=100)
except OutOfStock:
    print("Sorry, not enough stock")
```

### Show what is in stock

```python
from stockhold import in_stock, with_stock

in_stock(Product)                              # only products you can sell now
with_stock(Product).order_by("-stock_left")    # every product, most stock first
```

Each product gets a `stock_left` number that you can use in your templates.

### Stop one person from holding everything

```python
reserve(product, qty=2, customer=request.user, max_held=4)
```

This customer can't have more than 4 unpaid items on hold.

### Seats

For cinema, bus or event seats, make one record for each seat:

```python
from stockhold import add_seats, available_many, reserve_cart

add_seats(seats)                                      # put them on sale
free = available_many(seats)                          # {seat.pk: 1 if free, 0 if taken}

hold = reserve_cart([a1, a2], minutes=10)             # both seats, or none
hold.extend(minutes=5)                                # the customer needs more time
```

## Documentation

- [Getting started](https://github.com/sangitbm/django-stockhold/blob/main/docs/getting-started.md):
  build a small working shop, step by step
- [Checkout guide](https://github.com/sangitbm/django-stockhold/blob/main/docs/checkout-guide.md):
  add it to a real checkout, step by step
- [Seat booking guide](https://github.com/sangitbm/django-stockhold/blob/main/docs/seat-booking.md):
  cinema, bus and event seats
- [API reference](https://github.com/sangitbm/django-stockhold/blob/main/docs/api-reference.md):
  every function, error, model and command
- [How it works](https://github.com/sangitbm/django-stockhold/blob/main/docs/how-it-works.md):
  the design, its limits and common problems
- [Changelog](https://github.com/sangitbm/django-stockhold/blob/main/CHANGELOG.md)

## Contributing

Bug reports and pull requests are welcome on
[GitHub](https://github.com/sangitbm/django-stockhold/issues). To run the tests:

```bash
git clone https://github.com/sangitbm/django-stockhold.git
cd django-stockhold
pip install -e ".[dev]"
pytest
```

## License

[MIT](https://github.com/sangitbm/django-stockhold/blob/main/LICENSE)
