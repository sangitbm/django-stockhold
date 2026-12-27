"""Hold stock while a customer pays: from stockhold import add_stock, reserve"""

__all__ = [
    "HoldClosed",
    "LimitReached",
    "OutOfStock",
    "add_seats",
    "add_stock",
    "available",
    "available_many",
    "in_stock",
    "release_expired",
    "release_held",
    "reserve",
    "reserve_cart",
    "with_stock",
]


def __getattr__(name):
    # Loaded on first use, because Django must set up the models first.
    if name in __all__:
        from . import services

        return getattr(services, name)
    raise AttributeError(f"module 'stockhold' has no attribute {name!r}")
