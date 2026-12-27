# Getting started

You will build a shop where a customer can buy a product, pay or cancel, and never buy
something that is sold out. You only need Python 3.10 or newer. Copy each block exactly.

## 1. Create the project

```bash
pip install django-stockhold
django-admin startproject mysite
cd mysite
python manage.py startapp shop
```

Installing django-stockhold also installs Django.

## 2. Turn on the apps

In `mysite/settings.py`, add two lines at the top of the list that is already there:

```python
INSTALLED_APPS = [
    "stockhold",
    "shop",
    # keep the other lines
]
```

## 3. Copy these files

**`shop/models.py`**

```python
from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name
```

**`shop/admin.py`**

```python
from django.contrib import admin
from stockhold.admin import StockAdminMixin

from .models import Product


@admin.register(Product)
class ProductAdmin(StockAdminMixin, admin.ModelAdmin):
    pass
```

**`shop/views.py`**

```python
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from stockhold import HoldClosed, OutOfStock, reserve
from stockhold.models import Hold

from .models import Product


def home(request):
    return render(request, "shop/home.html", {"products": Product.objects.all()})


@require_POST
def buy(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    try:
        hold = reserve(product, qty=1, minutes=15)
    except OutOfStock:
        messages.error(request, "Sorry, this is sold out.")
        return redirect("home")
    request.session["hold_id"] = hold.id  # remember it for the next page
    return redirect("checkout")


def checkout(request):
    hold = get_object_or_404(Hold, id=request.session.get("hold_id"))
    return render(request, "shop/checkout.html", {"hold": hold})


@require_POST
def pay(request):
    # In a real shop, check with your payment company first.
    hold = get_object_or_404(Hold, id=request.session.get("hold_id"))
    try:
        hold.confirm()
        messages.success(request, "Thank you! Your order is complete.")
    except HoldClosed:
        messages.error(request, "Your time ran out. Please try again.")
    return redirect("home")


@require_POST
def cancel(request):
    hold = get_object_or_404(Hold, id=request.session.get("hold_id"))
    try:
        hold.release()
        messages.info(request, "Your order was cancelled.")
    except HoldClosed:
        messages.error(request, "This order is already paid.")
    return redirect("home")
```

**`shop/templates/shop/home.html`** (create the two folders first)

```html
{% load stockhold %}
<h1>My shop</h1>
{% for message in messages %}<p><b>{{ message }}</b></p>{% endfor %}

{% for product in products %}
  <form method="post" action="{% url 'buy' product.id %}">
    {% csrf_token %}
    {{ product.name }}: {{ product|available }} left
    <button>Buy</button>
  </form>
{% empty %}
  <p>No products yet. Add one in the admin.</p>
{% endfor %}
```

**`shop/templates/shop/checkout.html`**

```html
<h1>Checkout</h1>
{% for line in hold.lines.all %}
  <p>{{ line.quantity }} x {{ line.item }}</p>
{% endfor %}
<p>We are holding this for you for {{ hold.expires_at|timeuntil }}.</p>

<form method="post" action="{% url 'pay' %}">{% csrf_token %}<button>Pay</button></form>
<form method="post" action="{% url 'cancel' %}">{% csrf_token %}<button>Cancel</button></form>
```

**`mysite/urls.py`**

```python
from django.contrib import admin
from django.urls import path
from shop import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("buy/<int:product_id>/", views.buy, name="buy"),
    path("checkout/", views.checkout, name="checkout"),
    path("pay/", views.pay, name="pay"),
    path("cancel/", views.cancel, name="cancel"),
]
```

## 4. Start it

```bash
python manage.py makemigrations shop
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

## 5. Try it

1. Open http://127.0.0.1:8000/admin and log in.
2. Next to **Products**, click **Add**. Type a name, put `1` in **Add stock**, and save.
3. Open http://127.0.0.1:8000 and click **Buy**.
4. Open the shop in a private window. It shows **0 left**, and **Buy** says it is sold
   out, because you are holding the last one.
5. Go back and click **Cancel**. Refresh the private window, and it shows **1 left**.
6. Buy it again and click **Pay**. Now it is really sold.

## What just happened

You used only three stockhold steps:

| Code | Meaning |
|---|---|
| `reserve(product)` | Keep it for this customer |
| `hold.confirm()` | They paid |
| `hold.release()` | They cancelled |

If a customer closes the page, you don't have to do anything. The product goes back on
sale after 15 minutes.

## If something goes wrong

| You see | Do this |
|---|---|
| `No module named 'stockhold'` | Run `pip install django-stockhold` in the same environment |
| `no such table` | Run `python manage.py migrate` |
| `TemplateDoesNotExist` | Check that the files are in `shop/templates/shop/` |
| Every product shows `0 left` | Add stock on the product's admin page |

## Next

- [Checkout guide](checkout-guide.md): carts, orders and real payments
- [Seat booking guide](seat-booking.md): cinemas, buses and events
