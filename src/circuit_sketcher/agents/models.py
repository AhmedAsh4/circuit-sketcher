"""Chat models for the Quick Fix agent, and the error that means every model was busy."""
import os

import groq
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_google_genai import ChatGoogleGenerativeAI

_GOOGLE_PROVIDERS = ("google_genai:", "google-genai:", "gemini:")
_BUSY_CLASS_MARKERS = ("RateLimit", "ResourceExhausted")
_OUTAGE_ERRORS = (groq.APIConnectionError, genai_errors.ServerError)  # APITimeoutError is a subclass
_RATE_LIMIT_STATUS = 429
_SERVER_ERROR_MIN_STATUS = 500
MAX_OUTPUT_TOKENS = 900


class ModelBusy(Exception):
    """Every model failed with a rate-limit or provider error."""


def _model_from_env(var: str) -> BaseChatModel:
    name = os.environ.get(var, "").strip()
    if not name:
        raise RuntimeError(f"{var} is not set. Put an init_chat_model string such as 'google_genai:<model>' in .env.")
    if name.startswith(_GOOGLE_PROVIDERS):
        # GOOGLE_API_KEY is what the Plan 1 evals and langchain-google-genai already use.
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise RuntimeError("Set GEMINI_API_KEY (or GOOGLE_API_KEY) in .env for a Gemini model.")
        return _Gemini(model=name.split(":", 1)[1], google_api_key=key)
    # Groq's free tier caps output tokens per minute (1000 for qwen) and rejects any request whose
    # reserved output exceeds it, so every call 429'd before this cap. One step needs far fewer.
    return init_chat_model(name, max_tokens=MAX_OUTPUT_TOKENS)


class _Gemini(ChatGoogleGenerativeAI):
    """Gemini with tool parameters sent as raw JSON Schema.

    langchain-google-genai 4.5.4 rebuilds tool schemas itself and drops any union inside an array,
    so Gemini saw each edit op as an empty object (or a string) and could never send a real one.
    A ready `types.Tool` passes its converter untouched, and Gemini reads `anyOf` and `$defs` there.
    """

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        declarations = []
        for t in tools:
            fn = convert_to_openai_tool(t)["function"]
            declarations.append(genai_types.FunctionDeclaration(
                name=fn["name"], description=fn.get("description", ""),
                parameters_json_schema=fn.get("parameters") or {"type": "object", "properties": {}}))
        if tool_choice:
            kwargs["tool_choice"] = tool_choice
        return self.bind(tools=[genai_types.Tool(function_declarations=declarations)], **kwargs)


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


def is_rejected_tool_call(err: Exception) -> bool:
    """True when Groq refused the model's own tool call (400, code `tool_use_failed`).

    Groq validates tool arguments server side, so a model answer that breaks the schema arrives as
    an error instead of a message. It is a bad answer, not a bad request, so it means "no proposal".
    """
    if not isinstance(err, groq.BadRequestError) or not isinstance(err.body, dict):
        return False
    detail = err.body.get("error", err.body)
    return isinstance(detail, dict) and detail.get("code") == "tool_use_failed"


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
