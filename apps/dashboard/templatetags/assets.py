from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def asset(path):
    """A static file's URL with its modified time on the end, so browsers (a tablet in
    particular) fetch the new file after a rebuild instead of using a cached copy."""
    url = static(path)
    found = finders.find(path)
    if isinstance(found, str) and Path(found).exists():
        return f"{url}?v={int(Path(found).stat().st_mtime)}"
    return url
