# Checkout guide

This guide adds django-stockhold to a shop that has its own product and order models.
Install the package first, as shown in the [README](../README.md#install).

The steps match what the customer does:

| Customer | Your code | Stock |
|---|---|---|
| Views a product | `available(product)` | No change |
| Starts to pay | `reserve_cart(cart)` | Held |
| Pays | `hold.confirm()` | Sold |
| Cancels | `hold.release()` | Goes back |
| Leaves without paying | Nothing | Goes back when the time runs out |

## 1. Add your stock

Tell stockhold how many of each product you have:

```python
from stockhold import add_stock

add_stock(product, 10)
```

A product with no stock added counts as out of stock.

Or do it in the Django admin. Add `StockAdminMixin` to your product admin, and every
product page gets an **Add stock** box:

```python
from stockhold.admin import StockAdminMixin


@admin.register(Product)
class ProductAdmin(StockAdminMixin, admin.ModelAdmin):
    pass
```

## 2. Show what is available

```python
from stockhold import available


def product_page(request, pk):
    product = get_object_or_404(Product, pk=pk)
    return render(
        request, "product.html", {"product": product, "stock": available(product)}
    )
```

This number is only for display. Another customer can take the stock a second later, so
always let `reserve()` or `reserve_cart()` make the final decision.

## 3. Save the hold on your order

You need to find the hold again when the payment result arrives, so link it to your
order:

```python
class Order(models.Model):
    hold = models.ForeignKey("stockhold.Hold", on_delete=models.PROTECT)
    status = models.CharField(max_length=20, default="waiting")
```

Run `makemigrations` and `migrate` after adding the fields.

## 4. Hold the stock when checkout starts

```python
from django.contrib import messages
from django.shortcuts import redirect
from stockhold import OutOfStock, reserve_cart


def checkout(request):
    cart = get_cart(request)  # your code: [(product, quantity), ...]
    try:
        hold = reserve_cart(cart, minutes=15)
    except OutOfStock as error:
        messages.error(request, str(error))
        return redirect("cart")

    order = Order.objects.create(hold=hold)
    return redirect(get_payment_url(order))  # your code
```

If one product is out of stock, nothing in the cart is held.

Give customers enough time to pay. If your payment page closes after 10 minutes, a
15-minute hold is a good choice.

## 5. Confirm when the payment succeeds

```python
from stockhold import HoldClosed


def payment_succeeded(order):
    try:
        order.hold.confirm()
    except HoldClosed:
        # Paid too late, and the stock was already given back.
        first_time = Order.objects.filter(pk=order.pk, status="waiting").update(
            status="refunded"
        )
        if first_time:
            refund(order)  # your code
        return

    Order.objects.filter(pk=order.pk).update(status="paid")
```

Two things to remember:

- **Check that the payment is real before you call this.** Verify it with your payment
  gateway from your server. Never trust the "success" page address alone, because anyone
  can open it.
- **The gateway may send the same message twice.** `confirm()` is safe to repeat. The
  `first_time` check makes sure that a refund is also sent only once.

## 6. Release when the customer cancels

```python
def payment_cancelled(order):
    try:
        order.hold.release()
    except HoldClosed:
        return  # it was already paid, so keep the order
    Order.objects.filter(pk=order.pk).update(status="cancelled")
```

If the customer just closes the page, you don't have to do anything. The hold expires.

## 7. Optional: tidy up on a schedule

Expired holds are freed when another customer needs that stock, so your shop works
without this step. If you also want the numbers in the admin to stay up to date, run this
every few minutes with cron or Windows Task Scheduler:

```bash
python manage.py release_expired_holds
```

## Common situations

### The customer starts checkout twice

Each call to `reserve_cart()` makes a new hold. Release the old one first, so the
customer isn't competing with their own earlier attempt:

```python
if old_order and old_order.status == "waiting":
    payment_cancelled(old_order)
```

### An item is returned or damaged

```python
add_stock(product, 1, reason="returned by customer")
add_stock(product, -1, reason="damaged")
```

### You sell variants

Pass the object that you count. If every size has its own stock, use the variant and not
the product:

```python
add_stock(variant, 10)
reserve(variant)
```
