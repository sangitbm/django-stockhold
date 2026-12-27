# How it works

## Two numbers for each product

- `on_hand` is what you physically have.
- `reserved` is what is held for customers who are paying.

What you can sell is `on_hand - reserved`.

| Step | `on_hand` | `reserved` | Can be sold |
|---|---|---|---|
| Start | 10 | 0 | 10 |
| Customer reserves 2 | 10 | 2 | 8 |
| Customer pays | 8 | 0 | 8 |
| Or customer cancels | 10 | 0 | 10 |

## Why it doesn't oversell

The usual mistake is to read the stock, check it in Python and save it later. Two
customers can read the same number before either of them saves.

stockhold does the check and the change in one database command:

```python
StockItem.objects.filter(
    pk=item.pk, on_hand__gte=F("reserved") + qty
).update(reserved=F("reserved") + qty)
```

If it changes one row, the customer has the stock. If it changes none, there wasn't
enough. The database also has a rule that `reserved` can never be more than `on_hand`.

## Why it is safe to confirm twice

A hold can leave the `pending` status only once. If two payment messages arrive
together, one of them changes the status and sells the stock. The other finds that the
hold is already confirmed and does nothing.

## How holds expire without Celery

When a customer asks for stock and there isn't enough, stockhold looks for holds on those
products that have run out of time. It frees them and tries once more.

This means an expired hold can stay `pending` for a while if nobody needs the stock.
`available()` already ignores it, and a late payment can still be confirmed.

## Good to know

- **Database:** use PostgreSQL, MySQL or MariaDB for a live shop. The tests run on all of
  them. SQLite allows one write at a time, so it is best for development.
- **Speed:** customers who want the same product wait for each other for a moment. On a
  small 2-core test machine, one product handled about 400 reservations each second. If
  you expect many more than that, put a waiting room in front of your checkout.
- **Transactions:** don't contact your payment gateway inside `transaction.atomic()`
  after reserving stock. Other customers who want the same product would have to wait for
  the gateway. The same applies if you use `ATOMIC_REQUESTS`.
- **Deleted products:** deleting a product doesn't delete its stock record or history.

## Keeping your shop safe

The package adds no pages to your site, so customers can only do what your views allow.
Check these in your own code:

- **Whose hold is it?** Hold numbers are easy to guess: 1, 2, 3. Find a hold through the
  customer's own order or session, never with a number from the address alone.
- **Is the payment real?** Ask your payment gateway from your server before you call
  `confirm()`.
- **Set a limit.** Pass `customer` and `max_held`, or one person can hold everything.
- **Protect stock changes.** Only let staff reach a view that calls `add_stock()`.
- **Phone numbers are personal data.** If you pass one as `customer`, it is saved in your
  database. `delete_old_holds` removes customers who have no holds left.

## What it doesn't do

- Stock in several warehouses
- Drawing a seat map, which depends on your own page design
- Backorders, or selling below zero
- Payments, carts and orders, which stay in your own code

## Common problems

**`OutOfStock` for a product that you do have.** It probably has no stock record yet.
Call `add_stock(product, qty)` once. If your product has variants, check that you add
stock to and reserve the same object.

**`OutOfStock` when you remove stock.** Some of it is reserved. Wait for the hold to
finish, or release it.

**`no such table: stockhold_stockitem`.** Run `python manage.py migrate`.

**`No module named 'stockhold'`.** The package isn't installed in the environment that
runs your project. Activate it and run `pip install django-stockhold`.

**`This object isn't saved yet`.** The object has no ID yet. Call `product.save()` first.

**`Expected an object from your database`.** You passed an ID or a name. Get the object
first: `product = Product.objects.get(id=5)`.

**`qty must be a whole number`.** Values from a form are text. Use `int(...)` first.

**The admin shows less stock than `available()`.** Some holds have run out of time but
haven't been freed yet. Run `python manage.py release_expired_holds`.
