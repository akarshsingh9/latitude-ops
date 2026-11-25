import base64

from django import template

from apps.accounts.specimens import DATA_URL_PREFIX

register = template.Library()


@register.filter
def png_data_url(image):
    """Signature bytes (or a memoryview from the database) as a data: URL for <img>."""
    if not image:
        return ""
    return DATA_URL_PREFIX + base64.b64encode(bytes(image)).decode()


@register.filter
def whole(value):
    return f"{value:,.0f}"


@register.filter
def money(value):
    return f"{value:,.2f}"


@register.filter
def get_item(mapping, key):
    return mapping.get(key)
