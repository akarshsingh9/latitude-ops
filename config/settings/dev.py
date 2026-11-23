from .base import *  # noqa: F403
from .base import env

DEBUG = True

# Stand-in signable form (tests/signable) for the sign-off tests and the /dev/signoff-demo/ page.
INSTALLED_APPS = [*INSTALLED_APPS, "tests.signable"]  # noqa: F405
SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-only-change-me")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=["http://localhost:8000"])
