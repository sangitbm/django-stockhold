from django import template

from .. import services

register = template.Library()


@register.filter
def available(product):
    """{{ product|available }} shows how many can be bought now."""
    return services.available(product)
