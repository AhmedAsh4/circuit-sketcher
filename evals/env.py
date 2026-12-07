"""Load `.env` into os.environ without printing anything. Existing environment variables win.

Only the live and network paths call this (evals, scripts.record_replay, network tests), never the default
test run. A tiny parser, since python-dotenv is not a declared dependency.
"""
import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load_env(path: Path = ENV_FILE) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#") and value.strip():
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


# What a live run needs before it can build a model. The provider keys depend on the model strings,
# so a missing key still fails loudly where the model is built.
LIVE_VARS = ("QUICKFIX_MODEL", "FALLBACK_MODEL")


def missing_live_vars() -> list[str]:
    """Load .env, then name each of LIVE_VARS that is still unset."""
    load_env()
    return [name for name in LIVE_VARS if not os.environ.get(name)]


def require(name: str) -> str:
    load_env()
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is not set. Put it in .env (gitignored) or the environment.")
    return value
