# API reference

Import what you need from `stockhold`:

```python
from stockhold import add_stock, available, reserve
```

`adjust`, `confirm`, `release`, `extend` and `delete_old_holds` are in `stockhold.services`. Most projects
don't need them, because `hold.confirm()`, `hold.release()` and `hold.extend()` do the
same.

`product` can be any saved object from any of your models.

## Holding stock

### `reserve(product, qty=1, minutes=15, customer=None, max_held=None)`

Holds one product and returns a [`Hold`](#hold).

```python
hold = reserve(product, qty=2, minutes=30)
```

`customer` is a logged-in user, or a text such as a phone number. With `max_held=4`, that
customer can't have more than 4 unpaid items on hold, counting all products.

Raises `LimitReached` if the customer would go over `max_held`.
Raises `OutOfStock` if there isn't enough stock, or if the product has no stock record.
Raises `ValueError` if `qty` is less than 1 or `minutes` is 0 or less.

### `reserve_cart(lines, minutes=15, customer=None, max_held=None)`

Holds several products and returns one `Hold`. Either every line is held, or none are.

```python
hold = reserve_cart([(product, 2), (other_product, 1)])
```

For one of each, leave out the quantities. This is handy for seats:

```python
hold = reserve_cart([seat_a1, seat_a2])
```

If the same product appears twice, the quantities are added together. Raises the same
errors as `reserve()`, and `ValueError` if the cart is empty.

## Finishing a hold

### `hold.confirm()`

The customer paid. The stock is sold and leaves `on_hand`.

- Calling it again does nothing.
- It works after the time has run out, as long as the hold hasn't been freed yet.
- Raises `HoldClosed` if the hold was already released or has expired.

### `hold.release()`

The customer cancelled. The stock can be bought again.

- Calling it again does nothing, and neither does calling it on an expired hold.
- Raises `HoldClosed` if the hold was already confirmed.

### `hold.extend(minutes)`

Gives the customer more time, counted from the current `expires_at`.

- Raises `HoldClosed` if the hold has ended or its time has already run out.
- Raises `ValueError` if `minutes` is 0 or less.

`confirm(hold)`, `release(hold)` and `extend(hold, minutes)` do the same as these
methods.

### `release_held(customer)`

Frees everything this customer hasn't paid for, and returns how many holds it freed.

### `release_expired(items=None)`

Frees every hold that has run out of time, and returns how many it freed. Pass a list of
`StockItem` objects to check only those items.

## Managing stock

### `add_stock(product, qty, reason="stock added")`

Adds stock and returns the `StockItem`. The first call for a product starts tracking it.
Use a negative `qty` to remove stock.

Raises `OutOfStock` if you try to remove stock that is reserved or doesn't exist. Raises
`ValueError` if `qty` is 0 or more than 1,000,000,000. `reason` can be up to 100 characters.

### `adjust(item, qty, reason="adjusted")`

The same as `add_stock()`, but takes a `StockItem` and not a product.

### `add_seats(seats)`

Puts seats on sale with a stock of 1 each, and returns how many were new. Seats that are
already tracked don't change, even if they are sold, so it is safe to run again.

`seats` can be a list or a queryset. All the seats must be from the same model.

### `in_stock(products)`

Returns a queryset with only the products that can be bought now. Pass a model or a
queryset:

```python
in_stock(Product)
in_stock(Product.objects.filter(category=shoes)).order_by("name")
```

### `with_stock(products)`

Adds a `stock_left` number to every product, so you can filter and sort by it:

```python
for product in with_stock(Product).order_by("-stock_left"):
    print(product.name, product.stock_left)
```

### `available_many(products)`

Does the same as `available()` for many products at once, using 2 database queries.
Returns a dictionary of `{product.pk: number}`.

```python
free = available_many(Product.objects.all()[:50])
free[product.pk]
```

`products` can be a list or a queryset. Raises `ValueError` if they come from different
models, or if one isn't saved.

### `available(product)`

Returns how many can be bought right now. Holds that have run out of time don't count.
Returns 0 for a product with no stock record.

## Errors

| Error | Meaning | What to do |
|---|---|---|
| `OutOfStock` | There isn't enough free stock | Tell the customer |
| `LimitReached` | This customer already has too much on hold | Ask them to pay first |
| `HoldClosed` | The hold already ended in a different way | Refund a late payment, or ignore a late cancel |

## Models

Import these from `stockhold.models`. You can read them freely, but change stock only
through the functions above. Changing a number yourself skips the safety check and the
history.

### `StockItem`

The stock numbers for one product.

| Name | Meaning |
|---|---|
| `product` | Your product object |
| `on_hand` | How many you physically have |
| `reserved` | How many are held for customers who are paying |
| `available` | `on_hand - reserved`. Holds that ran out of time still count here until they are freed |
| `movements` | The history of this item, newest first |

### `Hold`

Stock set aside for one checkout.

| Name | Meaning |
|---|---|
| `status` | `pending`, `confirmed`, `released` or `expired` |
| `holder` | The customer, if you passed one |
| `expires_at` | When the time runs out |
| `created_at` | When the hold was made |
| `lines` | The products in this hold |

### `HoldLine`

One product in a hold: `hold`, `item` (a `StockItem`) and `quantity`.

### `StockMovement`

One row for every stock change.

| Name | Meaning |
|---|---|
| `item` | The `StockItem` that changed |
| `hold` | The hold that caused it, if there was one |
| `reason` | `stock added`, `seat added`, `reserved`, `confirmed`, `released`, `expired`, or your own text |
| `on_hand_change` | How much `on_hand` changed |
| `reserved_change` | How much `reserved` changed |
| `created_at` | When it happened |

```python
from stockhold.models import StockItem

item = StockItem.objects.get(pk=1)
for movement in item.movements.all():
    print(movement.created_at, movement.reason, movement.on_hand_change)
```

## Management commands

| Command | What it does |
|---|---|
| `python manage.py release_expired_holds` | Frees every hold that has run out of time |
| `python manage.py delete_old_holds --days 90` | Deletes unpaid holds that ended more than 90 days ago, and customers who have no holds left |

## Templates

```html
{% load stockhold %}

{{ product|available }} left
```

For a page with many products, use `with_stock()` in your view and show
`{{ product.stock_left }}`. It is faster.

## Admin

- **Your own product page:** add `StockAdminMixin` to get an **Add stock** box and an
  **In stock** column. Anyone who can edit the product can then change its stock.

  ```python
  from stockhold.admin import StockAdminMixin


  @admin.register(Product)
  class ProductAdmin(StockAdminMixin, admin.ModelAdmin):
      pass
  ```

- **Stock items** shows the numbers and history. Use **Adjust by** to add or remove
  stock.
- **Holds** is read-only, so nobody can change a customer's hold by accident.

## Settings

There are no settings. Choose the hold time with `minutes` when you reserve.
