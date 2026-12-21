"""Usage logging for every paid model call: model, tokens, latency, estimated cost, which part of the app asked.

One hook, `record()`, is called by the gateways. It writes a row to `llm_calls` (so spend can be summed and capped) and
hands the same call to the optional Langfuse exporter. Logging never raises: a logging failure must not break a request.
"""
import contextvars
import logging
import time
from contextlib import contextmanager

from ..config import settings

log = logging.getLogger("tenderlens.usage")

# What the call was for (tender id, "firm:3", ...), set by the code that triggers the call.
_ref: contextvars.ContextVar[str] = contextvars.ContextVar("llm_ref", default="")


@contextmanager
def usage_ref(ref: str):
    token = _ref.set(ref)
    try:
        yield
    finally:
        _ref.reset(token)


# USD per 1M tokens as (input, output). These are ESTIMATES from published list prices and may be out of date:
# check the provider's pricing page and adjust. Reasoning tokens are already inside the output count.
PRICES: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),  # list price 2026-12-21; prompts over 272K tokens cost more
    "gpt-5-nano": (0.05, 0.40),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-5": (1.25, 10.00),
    "text-embedding-3-small": (0.02, 0.0),
    "text-embedding-3-large": (0.13, 0.0),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Estimated USD, or None when the model has no known price (Gemini, local models: not guessed)."""
    price = PRICES.get(model)
    if price is None:
        base = max((k for k in PRICES if model.startswith(k)), key=len, default=None)  # e.g. gpt-5-mini-2025-08-07
        price = PRICES.get(base) if base else None
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)


class BudgetExceeded(RuntimeError):
    """The configured spend cap has been reached; paid calls are refused until it is raised."""


def total_spend_usd() -> float:
    from sqlalchemy import func
    from ..db import SessionLocal
    from ..models import LLMCall
    with SessionLocal() as db:
        logged = db.query(func.coalesce(func.sum(LLMCall.cost_usd), 0.0)).scalar() or 0.0
    return float(logged) + settings.spend_baseline_usd


def check_budget() -> None:
    """Call before a paid request. Off unless SPEND_CAP_USD is set above 0."""
    cap = settings.spend_cap_usd
    if cap > 0 and total_spend_usd() >= cap:
        raise BudgetExceeded(f"Spend cap of ${cap:.2f} reached; raise SPEND_CAP_USD to continue.")


class Tracked:
    """One model call in flight. The gateway fills in what the provider reported; `track` stores it when the block ends."""

    def __init__(self, provider: str, model: str, purpose: str, prompt: str | None):
        self.provider, self.model, self.purpose, self.prompt = provider, model, purpose, prompt
        self.ref = _ref.get()
        self.ok, self.error = True, ""
        self.input_tokens = self.output_tokens = self.reasoning_tokens = 0
        self.output: str | None = None
        self._t0 = time.perf_counter()
        from . import tracing
        self._span = tracing.start(self)  # None unless Langfuse is configured; started now so its latency is real

    def usage(self, input_tokens: int = 0, output_tokens: int = 0, reasoning_tokens: int = 0, output: str | None = None):
        self.input_tokens, self.output_tokens, self.reasoning_tokens = input_tokens, output_tokens, reasoning_tokens
        self.output = output

    def fail(self, error: str) -> None:
        self.ok, self.error = False, error[:200]

    def _finish(self) -> None:
        self.latency_ms = int((time.perf_counter() - self._t0) * 1000)
        self.cost_usd = estimate_cost(self.model, self.input_tokens, self.output_tokens) if self.provider != "ollama" else 0.0
        try:
            from ..db import SessionLocal
            from ..models import LLMCall
            with SessionLocal() as db:
                db.add(LLMCall(provider=self.provider, model=self.model, purpose=self.purpose, ref=self.ref,
                               input_tokens=self.input_tokens, output_tokens=self.output_tokens,
                               reasoning_tokens=self.reasoning_tokens, latency_ms=self.latency_ms,
                               cost_usd=self.cost_usd, ok=self.ok, error=self.error))
                db.commit()
        except Exception:  # noqa: BLE001 - logging must never break the request
            log.exception("could not store llm call")
        try:
            from . import tracing
            tracing.finish(self._span, self)
        except Exception:  # noqa: BLE001
            log.exception("could not export llm trace")


@contextmanager
def track(provider: str, model: str, purpose: str, prompt: str | None = None):
    """Wrap one paid call. An exception inside is logged as a failed call and re-raised unchanged:

        with track("openai", model, "qa", prompt) as t:
            ...call the API...
            t.usage(input_tokens=..., output_tokens=..., output=text)
    """
    t = Tracked(provider, model, purpose, prompt)
    try:
        yield t
    except BaseException as e:  # noqa: BLE001
        t.fail(repr(e))
        raise
    finally:
        t._finish()


def summary(db, days: int = 30) -> dict:
    """Totals for the last `days` days by purpose, model and day, plus the all-time total against the cap."""
    from datetime import datetime, timedelta
    from sqlalchemy import func
    from ..models import LLMCall
    since = datetime.utcnow() - timedelta(days=days)
    rows = db.query(LLMCall).filter(LLMCall.created_at >= since)

    def group(col):
        q = db.query(col, func.count(LLMCall.id), func.coalesce(func.sum(LLMCall.input_tokens), 0),
                     func.coalesce(func.sum(LLMCall.output_tokens), 0), func.coalesce(func.sum(LLMCall.cost_usd), 0.0),
                     func.coalesce(func.avg(LLMCall.latency_ms), 0)).filter(LLMCall.created_at >= since).group_by(col)
        return [{"key": str(k), "calls": n, "input_tokens": int(i), "output_tokens": int(o),
                 "cost_usd": round(float(c), 4), "avg_latency_ms": int(a)} for k, n, i, o, c, a in q.order_by(col)]

    total = total_spend_usd()
    cap = settings.spend_cap_usd
    return {
        "days": days,
        "calls": rows.count(),
        "failed_calls": rows.filter(LLMCall.ok.is_(False)).count(),
        "unpriced_calls": rows.filter(LLMCall.cost_usd.is_(None)).count(),
        "cost_usd": round(float(db.query(func.coalesce(func.sum(LLMCall.cost_usd), 0.0))
                                .filter(LLMCall.created_at >= since).scalar() or 0.0), 4),
        "by_purpose": group(LLMCall.purpose), "by_model": group(LLMCall.model),
        "by_day": group(func.date(LLMCall.created_at)),
        "all_time_usd_including_baseline": round(total, 4),
        "spend_cap_usd": cap or None,
        "remaining_usd": round(cap - total, 4) if cap > 0 else None,
    }
