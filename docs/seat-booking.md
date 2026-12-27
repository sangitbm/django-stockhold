# Seat booking guide

Use this guide for cinema seats, bus seats, event seats, or anything else where each
place can be sold only once. Install the package first, as shown in the
[README](../README.md#install).

The idea is simple: **one record for each seat, with a stock of 1**.

## 1. Make a seat model

Each show needs its own seats, because A1 at 4 pm and A1 at 7 pm are sold separately.

```python
class Show(models.Model):
    movie = models.CharField(max_length=100)
    starts_at = models.DateTimeField()


class ShowSeat(models.Model):
    show = models.ForeignKey(Show, on_delete=models.CASCADE)
    number = models.CharField(max_length=5)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["show", "number"], name="one_seat_per_show")
        ]

    def __str__(self):
        return f"Seat {self.number}"
```

## 2. Create the seats for a show

```python
from django.db import transaction
from stockhold import add_seats


def create_seats(show):
    with transaction.atomic():
        for row in "ABCDE":
            for number in range(1, 11):
                ShowSeat.objects.get_or_create(show=show, number=f"{row}{number}")
        add_seats(ShowSeat.objects.filter(show=show))
```

Use `add_seats()` for seats, not `add_stock()`. Running `add_seats()` again changes
nothing, but running `add_stock(seat, 1)` twice would let you sell the same seat twice.

## 3. Show the seat map

```python
from stockhold import available_many


def seat_map(request, show_id):
    seats = list(ShowSeat.objects.filter(show_id=show_id).order_by("pk"))
    free = available_many(seats)
    for seat in seats:
        seat.is_free = free[seat.pk] > 0
    return render(request, "seat_map.html", {"seats": seats, "show_id": show_id})
```

```html
<form method="post" action="{% url 'hold_seats' show_id %}">
  {% csrf_token %}
  {% for seat in seats %}
    <label>
      <input type="checkbox" name="seat" value="{{ seat.pk }}"
             {% if not seat.is_free %}disabled{% endif %}>
      {{ seat.number }}
    </label>
  {% endfor %}
  <button>Continue</button>
</form>
```

An open page doesn't update by itself. Someone can take a seat while the customer is
choosing, so the next step always makes the final decision.

## 4. Hold the chosen seats

```python
from stockhold import OutOfStock, reserve_cart


@require_POST
def hold_seats(request, show_id):
    chosen = set(request.POST.getlist("seat"))
    seats = [
        seat
        for seat in ShowSeat.objects.filter(show_id=show_id)
        if str(seat.pk) in chosen
    ]
    if not seats:
        messages.error(request, "Choose at least one seat.")
        return redirect("seat_map", show_id)
    try:
        hold = reserve_cart(seats, minutes=10)
    except OutOfStock as error:
        messages.error(request, str(error))
        return redirect("seat_map", show_id)

    order = Order.objects.create(hold=hold)
    return redirect("pay", order.pk)
```

If one seat is taken, none of them are held. A family never ends up with half its seats.

For payment and cancelling, follow steps 3, 5 and 6 of the
[checkout guide](checkout-guide.md#3-save-the-hold-on-your-order).

## 5. Give the customer more time

```python
from stockhold import HoldClosed


@require_POST
def more_time(request, order_id):
    order = get_object_or_404(Order, pk=order_id)  # also check that it is their order
    try:
        order.hold.extend(minutes=5)
    except HoldClosed:
        messages.error(request, "Your time ran out. Please choose your seats again.")
        return redirect("home")
    return redirect("pay", order.pk)
```

Limit how many times a customer can do this. Otherwise someone could keep a seat for
hours without paying.

## 6. Refund a ticket

After you refund the customer, put the seat back on sale:

```python
add_stock(seat, 1, reason="ticket refunded")
```

Run this only once for each refund.

## Buses with stops

If passengers can get off along the way, make one record for each part of the route:

| Seat | Part |
|---|---|
| 5 | Kathmandu to Mugling |
| 5 | Mugling to Pokhara |

A passenger for the whole trip reserves both parts with one `reserve_cart()` call. If
someone gets off at Mugling, you can still sell the second part.
