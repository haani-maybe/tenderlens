"""Optional Langfuse tracing for every model call (see usage.track). Off unless LANGFUSE_PUBLIC_KEY and
LANGFUSE_SECRET_KEY are set; any failure here is swallowed so tracing can never break a request.

Each call becomes one observation (a "generation", or an "embedding" for vectors) with its model, token usage, our
estimated cost, latency and error state. Prompts and outputs are sent too unless LANGFUSE_CAPTURE_CONTENT=false,
truncated to LANGFUSE_MAX_CHARS characters. Tender text goes only to the Langfuse you point it at (self-hosted by default).
"""
import atexit
import logging

from ..config import settings

log = logging.getLogger("tenderlens.tracing")
_client = None
_tried = False


def _lf():
    """The shared Langfuse client, created on first use; None when tracing is off or the package is missing."""
    global _client, _tried
    if _tried:
        return _client
    _tried = True
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return None
    try:
        from langfuse import Langfuse
        _client = Langfuse(public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key,
                           base_url=settings.langfuse_host)
        atexit.register(_client.flush)  # send what is still buffered when the process stops
    except Exception:  # noqa: BLE001
        log.exception("Langfuse could not start; tracing is off")
        _client = None
    return _client


def _clip(text: str | None) -> str | None:
    if text is None or not settings.langfuse_capture_content:
        return None
    limit = settings.langfuse_max_chars
    return text if len(text) <= limit else text[:limit] + f"\n[... {len(text) - limit} more characters not sent]"


def start(call) -> object | None:
    """Open the observation before the API call so Langfuse measures the real latency."""
    lf = _lf()
    if lf is None:
        return None
    try:
        return lf.start_observation(
            name=call.purpose, as_type="embedding" if call.purpose == "embed" else "generation",
            model=call.model, input=_clip(call.prompt),
            metadata={"provider": call.provider, "ref": call.ref, "app": "tenderlens"})
    except Exception:  # noqa: BLE001
        log.exception("could not start trace")
        return None


def finish(span, call) -> None:
    if span is None:
        return
    try:
        usage = {"input": call.input_tokens, "output": call.output_tokens,
                 "total": call.input_tokens + call.output_tokens}
        if call.reasoning_tokens:
            usage["reasoning"] = call.reasoning_tokens
        kwargs = {"output": _clip(call.output), "usage_details": usage}
        if call.cost_usd is not None:
            kwargs["cost_details"] = {"total": call.cost_usd}  # our estimate; Langfuse may also infer its own from the model name
        if not call.ok:
            kwargs.update(level="ERROR", status_message=call.error)
        span.update(**kwargs)
        span.end()
    except Exception:  # noqa: BLE001
        log.exception("could not finish trace")
