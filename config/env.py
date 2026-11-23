import os
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env() -> None:
    """Load BASE_DIR/.env (absolute path: the scheduled task's working dir is not guaranteed)."""
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        environ.Env.read_env(env_file)


def default_settings_module() -> str:
    """Dev settings only when DJANGO_DEBUG=1; anything else is production."""
    load_env()
    return (
        "config.settings.dev" if os.environ.get("DJANGO_DEBUG") == "1" else "config.settings.prod"
    )
