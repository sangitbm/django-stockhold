# API reference

Import everything on this page from `stockhold.services`, unless it says otherwise.

`product` can be any saved object from any of your models.

## Holding stock

### `reserve(product, qty=1, minutes=15)`

Holds one product and returns a [`Hold`](#hold).

```python
hold = reserve(product, qty=2, minutes=30)
```

Raises `OutOfStock` if there isn't enough stock, or if the product has no stock record.
Raises `ValueError` if `qty` is less than 1 or `minutes` is 0 or less.

### `reserve_cart(lines, minutes=15)`

Holds several products and returns one `Hold`. Either every line is held, or none are.

```python
hold = reserve_cart([(product, 2), (other_product, 1)])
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

`confirm(hold)` and `release(hold)` do the same as these methods.

### `release_expired(items=None)`

Frees every hold that has run out of time, and returns how many it freed. Pass a list of
`StockItem` objects to check only those items.

## Managing stock

### `add_stock(product, qty, reason="stock added")`

Adds stock and returns the `StockItem`. The first call for a product starts tracking it.
Use a negative `qty` to remove stock.

Raises `OutOfStock` if you try to remove stock that is reserved or doesn't exist. Raises
`ValueError` if `qty` is 0. `reason` can be up to 100 characters.

### `adjust(item, qty, reason="adjusted")`

The same as `add_stock()`, but takes a `StockItem` and not a product.

### `available(product)`

Returns how many can be bought right now. Holds that have run out of time don't count.
Returns 0 for a product with no stock record.

## Errors

| Error | Meaning | What to do |
|---|---|---|
| `OutOfStock` | There isn't enough free stock | Tell the customer |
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
| `reason` | `stock added`, `reserved`, `confirmed`, `released`, `expired`, or your own text |
| `on_hand_change` | How much `on_hand` changed |
| `reserved_change` | How much `reserved` changed |
| `created_at` | When it happened |

```python
from stockhold.models import StockItem

item = StockItem.objects.get(pk=1)
for movement in item.movements.all():
    print(movement.created_at, movement.reason, movement.on_hand_change)
```

## Management command

```bash
python manage.py release_expired_holds
```

Frees every hold that has run out of time.

## Admin

- **Stock items** shows the numbers and history. Use **Adjust by** to add or remove
  stock.
- **Holds** is read-only, so nobody can change a customer's hold by accident.

## Settings

There are no settings. Choose the hold time with `minutes` when you reserve.
