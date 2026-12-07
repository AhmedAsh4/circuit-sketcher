"""Chat models for the Quick Fix agent, and the error that means every model was busy."""
import os

import groq
from google.genai import errors as genai_errors
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

_GOOGLE_PROVIDERS = ("google_genai:", "google-genai:", "gemini:")
_BUSY_CLASS_MARKERS = ("RateLimit", "ResourceExhausted")
_OUTAGE_ERRORS = (groq.APIConnectionError, genai_errors.ServerError)  # APITimeoutError is a subclass
_RATE_LIMIT_STATUS = 429
_SERVER_ERROR_MIN_STATUS = 500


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


def _http_status(err: Exception) -> int | None:
    # groq errors expose `status_code`; google.genai errors expose `code`. Neither is on both.
    for attr in ("status_code", "code"):
        value = getattr(err, attr, None)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def is_busy_error(err: Exception) -> bool:
    """True when the model is rate limited or its provider is down, false for anything else.

    True if any of these holds:
    - the HTTP status (`status_code` on groq errors, `code` on google.genai errors) is 429 or 5xx;
    - the error is a connection or timeout error (groq.APIConnectionError and its subclass
      APITimeoutError) or a google.genai ServerError;
    - the class, or any parent class, has a name containing "RateLimit" or "ResourceExhausted"
      (covers langchain's wrappers and google.api_core).
    Everything else propagates unchanged: 400, 401, 403, 404, 422 and non-provider errors, so a wrong
    key or a bad request never reads as "busy".
    ModelFallbackMiddleware re-raises the last exception when every model fails, so this is
    applied to that one exception.
    """
    status = _http_status(err)
    if status is not None and (status == _RATE_LIMIT_STATUS or status >= _SERVER_ERROR_MIN_STATUS):
        return True
    if isinstance(err, _OUTAGE_ERRORS):
        return True
    return any(marker in cls.__name__ for cls in type(err).__mro__ for marker in _BUSY_CLASS_MARKERS)
