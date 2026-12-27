# Changelog

## 0.3.0

- Added `in_stock()` and `with_stock()`, to filter and sort products by stock.
- Added a limit for each customer: `reserve(..., customer=request.user, max_held=4)`.
- Added `release_held(customer)`, which frees what a customer hasn't paid for.
- Added the `delete_old_holds` command, which keeps the tables small.
- You can sort by the "In stock" column in the admin.
- Now also tested on MySQL and MariaDB.
- Run `python manage.py migrate` after you update.

## 0.2.0

- Added `available_many()`, which checks a whole seat map or product list in 2 queries.
- Added `add_seats()`, which puts seats on sale and is safe to run again.
- Added `hold.extend()`, which gives a customer more time.
- Added `StockAdminMixin`, which puts an "Add stock" box on your own product admin.
- Added the `{{ product|available }}` template filter.
- You can now write `from stockhold import reserve`. The old import still works.
- `reserve_cart()` also accepts a plain list of seats or products, for one of each.
- Common mistakes now give an error that says how to fix them.
- Added a getting started guide and a seat booking guide.
- There are no new migrations.

## 0.1.2

- Clearer examples in the documentation.
- No changes to the code.

## 0.1.1

- Added full documentation: a checkout guide, an API reference and how it works.
- Rewrote the README.
- No changes to the code.

## 0.1.0

- First release.
