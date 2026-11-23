from .dev import *  # noqa: F403

# Fast hasher for tests only; production uses Argon2 (see base.py).
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
