"""Chat models for the Quick Fix agent, and the error that means every model was busy."""
import os

import groq
from google.genai import errors as genai_errors
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

_GOOGLE_PROVIDERS = ("google_genai:", "google-genai:", "gemini:")
_BUSY_CLASS_MARKERS = ("RateLimit", "ResourceExhausted")
_PROVIDER_ERRORS = (groq.APIError, genai_errors.APIError)


class ModelBusy(Exception):
    """Every model failed with a rate-limit or provider error."""


def _model_from_env(var: str) -> BaseChatModel:
    name = os.environ.get(var, "").strip()
    if not name:
        raise RuntimeError(f"{var} is not set. Put an init_chat_model string such as 'google_genai:<model>' in .env.")
    if name.startswith(_GOOGLE_PROVIDERS):
        return init_chat_model(name, google_api_key=os.environ["GEMINI_API_KEY"])
    return init_chat_model(name)


def primary_model() -> BaseChatModel:
    return _model_from_env("QUICKFIX_MODEL")


def fallback_model() -> BaseChatModel:
    return _model_from_env("FALLBACK_MODEL")


def is_busy_error(err: Exception) -> bool:
    """True for a rate-limit or provider failure, false for anything else.

    Rule, in order: an error from the Groq or Google GenAI SDK base class (`APIError`); an error
    with `status_code == 429`; an error whose class, or any parent class, has a name containing
    "RateLimit" or "ResourceExhausted" (this covers langchain's wrappers and google.api_core).
    ModelFallbackMiddleware re-raises the last exception when every model fails, so this is
    applied to that one exception. Nothing broader is caught.
    """
    if isinstance(err, _PROVIDER_ERRORS):
        return True
    if getattr(err, "status_code", None) == 429:
        return True
    return any(marker in cls.__name__ for cls in type(err).__mro__ for marker in _BUSY_CLASS_MARKERS)
