"""Hold stock while a customer pays: from stockhold import add_stock, reserve"""

__all__ = [
    "HoldClosed",
    "OutOfStock",
    "add_seats",
    "add_stock",
    "available",
    "available_many",
    "release_expired",
    "reserve",
    "reserve_cart",
]


def __getattr__(name):
    # Loaded on first use, because Django must set up the models first.
    if name in __all__:
        from . import services

        return getattr(services, name)
    raise AttributeError(f"module 'stockhold' has no attribute {name!r}")
