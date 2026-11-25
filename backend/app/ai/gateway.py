"""Single entry point for model calls. Swap implementations via settings."""
import json
import re
import time

import httpx

from ..config import settings
from ..services.embeddings import normalize
from .prompts import EXTRACT_V2, QA_V1
from .usage import BudgetExceeded, check_budget, record


class AIGateway:
    embed_model_id = ""  # tags stored vectors so different models are never compared

    def extract_requirements(self, pages: list[str]) -> dict:
        raise NotImplementedError

    def answer_question(self, question: str, passages: list[dict]) -> dict:
        raise NotImplementedError

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        """kind: "document" (tenders) or "query" (firm profile). Returns unit-length vectors."""
        raise NotImplementedError


    def classify_relevance(self, prompt: str, model: str | None = None) -> dict:
        """Returns the model's JSON answer, e.g. {"relevant": true}. Parse with parse_relevance()."""
        raise NotImplementedError


def _passages(passages: list[dict]) -> str:
    return "\n".join(f"[PAGE {p['page']}]\n{p['text']}\n" for p in passages)


def _document(pages: list[str]) -> str:
    return "\n".join(f"[PAGE {i + 1}]\n{t}" for i, t in enumerate(pages))


class GeminiGateway(AIGateway):
    @property
    def embed_model_id(self) -> str:
        return f"gemini:{settings.embed_model}"

    URL ="https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def _call(self, model: str, prompt: str, purpose: str = "llm") -> dict:
        check_budget()
        t0 = time.perf_counter()
        ms = lambda: int((time.perf_counter() - t0) * 1000)  # noqa: E731
        try:
            r = httpx.post(
                self.URL.format(model=model),
                headers={"x-goog-api-key": settings.gemini_api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
                },
                timeout=120,
            )
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001
            record(provider="gemini", model=model, purpose=purpose, latency_ms=ms(), ok=False, error=repr(e), prompt=prompt)
            raise
        data = r.json()
        u = data.get("usageMetadata") or {}
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        record(provider="gemini", model=model, purpose=purpose, latency_ms=ms(),
               input_tokens=u.get("promptTokenCount", 0),
               output_tokens=u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0),
               reasoning_tokens=u.get("thoughtsTokenCount", 0), prompt=prompt, output=text)
        return json.loads(text)

    def extract_requirements(self, pages: list[str]) -> dict:
        prompt = EXTRACT_V2.replace("{document}", _document(pages))
        try:
            return self._call(settings.gemini_extract_model, prompt, "extract")
        except BudgetExceeded:
            raise
        except (ValueError, KeyError, httpx.HTTPError):
            # fallback chain: retry on the larger model
            return self._call(settings.gemini_reason_model, prompt, "extract")


    def answer_question(self, question: str, passages: list[dict]) -> dict:
        prompt = QA_V1.replace("{question}", question).replace("{passages}", _passages(passages))
        return self._call(settings.gemini_reason_model, prompt, "qa")


    def classify_relevance(self, prompt: str, model: str | None = None) -> dict:
        return self._call(model or settings.gemini_extract_model, prompt, "relevance")

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        task ="RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"
        model = f"models/{settings.embed_model}"
        check_budget()
        t0 = time.perf_counter()
        ms = lambda: int((time.perf_counter() - t0) * 1000)  # noqa: E731
        try:
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/{model}:batchEmbedContents",
                headers={"x-goog-api-key": settings.gemini_api_key},
                json={"requests": [{"model": model, "content": {"parts": [{"text": t[:8000]}]}, "taskType": task,
                                    "outputDimensionality": 768} for t in texts]},
                timeout=60,
            )
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001
            record(provider="gemini", model=settings.embed_model, purpose="embed", latency_ms=ms(), ok=False, error=repr(e))
            raise
        record(provider="gemini", model=settings.embed_model, purpose="embed", latency_ms=ms())  # the API reports no token count
        return [normalize(e["values"]) for e in r.json()["embeddings"]]


class OpenAIGateway(AIGateway):
    """OpenAI Chat Completions (JSON mode) and Embeddings. Also works with OpenAI-compatible servers via OPENAI_BASE_URL."""

    EMBED_DIMS = 768  # same width as the Gemini vectors; text-embedding-3 models support shortening

    @property
    def embed_model_id(self) -> str:
        return f"openai:{settings.openai_embed_model}"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {settings.openai_api_key}"}

    def _call(self, model: str, prompt: str, purpose: str = "llm") -> dict:
        check_budget()
        body = {"model": model, "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"}}
        if not model.startswith(("gpt-5", "o1", "o3", "o4")):
            body["temperature"] = 0  # reasoning models only accept the default
        t0 = time.perf_counter()
        ms = lambda: int((time.perf_counter() - t0) * 1000)  # noqa: E731
        try:
            r = httpx.post(f"{settings.openai_base_url.rstrip('/')}/chat/completions",
                           headers=self._headers(), json=body, timeout=120)
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001 - recorded, then re-raised for the caller's fallback logic
            record(provider="openai", model=model, purpose=purpose, latency_ms=ms(), ok=False, error=repr(e), prompt=prompt)
            raise
        data = r.json()
        choice = data["choices"][0]
        u = data.get("usage") or {}
        ok = choice.get("finish_reason") != "length"
        # Tokens are billed even when the answer is truncated, so log before raising.
        record(provider="openai", model=model, purpose=purpose, latency_ms=ms(), ok=ok,
               error="" if ok else "truncated", input_tokens=u.get("prompt_tokens", 0),
               output_tokens=u.get("completion_tokens", 0),
               reasoning_tokens=(u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
               prompt=prompt, output=choice["message"].get("content"))
        if not ok:
            raise ValueError("OpenAI response was truncated")
        return json.loads(choice["message"]["content"])

    def extract_requirements(self, pages: list[str]) -> dict:
        prompt = EXTRACT_V2.replace("{document}", _document(pages))
        try:
            return self._call(settings.openai_extract_model, prompt, "extract")
        except BudgetExceeded:
            raise
        except (ValueError, KeyError, httpx.HTTPError):
            return self._call(settings.openai_reason_model, prompt, "extract")

    def answer_question(self, question: str, passages: list[dict]) -> dict:
        prompt = QA_V1.replace("{question}", question).replace("{passages}", _passages(passages))
        return self._call(settings.openai_reason_model, prompt, "qa")

    def classify_relevance(self, prompt: str, model: str | None = None) -> dict:
        return self._call(model or settings.openai_extract_model, prompt, "relevance")

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        # OpenAI embeddings take no query/document task type, so `kind` is unused.
        check_budget()
        model = settings.openai_embed_model
        t0 = time.perf_counter()
        ms = lambda: int((time.perf_counter() - t0) * 1000)  # noqa: E731
        try:
            r = httpx.post(
                f"{settings.openai_base_url.rstrip('/')}/embeddings",
                headers=self._headers(),
                json={"model": model, "input": [t[:8000] for t in texts], "dimensions": self.EMBED_DIMS},
                timeout=60,
            )
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001
            record(provider="openai", model=model, purpose="embed", latency_ms=ms(), ok=False, error=repr(e))
            raise
        body = r.json()
        record(provider="openai", model=model, purpose="embed", latency_ms=ms(),
               input_tokens=(body.get("usage") or {}).get("prompt_tokens", 0))
        data = sorted(body["data"], key=lambda d: d["index"])
        if len(data) != len(texts):
            raise ValueError("OpenAI returned the wrong number of embeddings")
        return [normalize(d["embedding"]) for d in data]


_NUM = r"(?:Rs\.?|PKR)\s*([\d,\.]+)\s*(million|billion|crore|lac|lakh)?"
_MULT = {"million": 10**6, "billion": 10**9, "crore": 10**7, "lac": 10**5, "lakh": 10**5, "": 1}
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _amount(m: re.Match) -> int:
    n = float(m.group(1).replace(",", "").rstrip("."))
    return int(n * _MULT[(m.group(2) or "").lower()])


class MockGateway(AIGateway):
    """Offline regex extractor so the app runs without an API key (not production quality)."""

    def extract_requirements(self, pages: list[str]) -> dict:
        out: dict = {"required_documents": [], "criteria": [], "bid_security_forms": []}
        for i, text in enumerate(pages, start=1):
            for line in (ln.strip() for ln in text.splitlines()):
                low = line.lower()
                m = re.search(_NUM, line, re.I)
                d = re.search(r"(?:closing|deadline|last date)[^\d]*(\d{4}-\d{2}-\d{2})", low)
                if d:
                    out["closing_date"] = d.group(1)
                if "turnover" in low and m:
                    y = re.search(r"(\d+)\s*(?:financial\s+)?years", low)
                    out["criteria"].append({"type": "min_turnover", "text": line, "quote": line, "page": i,
                                            "amount_pkr": _amount(m), "years": int(y.group(1)) if y else 1})
                elif "similar" in low and ("contract" in low or "assignment" in low):
                    c = re.search(r"\b(\d+|one|two|three|four|five)\b", low)
                    cnt = None
                    if c:
                        cnt = int(c.group(1)) if c.group(1).isdigit() else _WORDS[c.group(1)]
                    out["criteria"].append({"type": "similar_contracts", "text": line, "quote": line, "page": i,
                                            "count": cnt, "amount_pkr": _amount(m) if m else None})
                elif "years" in low and "experience" in low:
                    y = re.search(r"(\d+)\s*years", low)
                    out["criteria"].append({"type": "min_experience_years", "text": line, "quote": line,
                                            "page": i, "years": int(y.group(1)) if y else None})
                elif "epads" in low and "regist" in low:
                    out["criteria"].append({"type": "epads_registration", "text": line, "quote": line, "page": i})
                elif "active taxpayer" in low:
                    out["criteria"].append({"type": "atl_status", "text": line, "quote": line, "page": i})
                elif "bid security" in low and m:
                    out["bid_security_amount_pkr"] = _amount(m)
                    out["bid_security_forms"] = [f for f in ("pay order", "bank guarantee", "demand draft",
                                                             "call deposit") if f in low]
                elif low.startswith(("- ", "* ")) and ("certificate" in low or "affidavit" in low):
                    out["required_documents"].append({"text": line.lstrip("-* "), "quote": line, "page": i})
        out["title"] = next((ln.strip() for ln in pages[0].splitlines() if ln.strip()), "") if pages else ""
        return out


    def answer_question(self, question: str, passages: list[dict]) -> dict:
        """Extractive: return the best-matching line of the top passage."""
        if not passages:
            return {"answer": "Not stated in the document.", "citations": []}
        q = set(re.findall(r"[a-z0-9]+", question.lower()))
        top = passages[0]
        lines = [ln.strip() for ln in top["text"].splitlines() if ln.strip()]
        best = max(lines, key=lambda ln: len(q & set(re.findall(r"[a-z0-9]+", ln.lower()))))
        return {"answer": best, "citations": [{"page": top["page"], "quote": best}]}


class OllamaGateway(AIGateway):
    """Local models via Ollama: the relevance classifier (Qwen few-shot or the QLoRA fine-tune) and BGE-M3 embeddings."""

    @property
    def embed_model_id(self) -> str:
        return f"ollama:{settings.ollama_embed_model}"

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        # BGE-M3 needs no query/document prefix, so `kind` is unused.
        t0 = time.perf_counter()
        r = httpx.post(
            f"{settings.ollama_url.rstrip('/')}/api/embed",
            json={"model": settings.ollama_embed_model, "input": [t[:8000] for t in texts]},
            timeout=120,
        )
        r.raise_for_status()
        record(provider="ollama", model=settings.ollama_embed_model, purpose="embed",
               latency_ms=int((time.perf_counter() - t0) * 1000), input_tokens=r.json().get("prompt_eval_count", 0))
        vecs = r.json()["embeddings"]
        if len(vecs) != len(texts):
            raise ValueError("Ollama returned the wrong number of embeddings")
        return [normalize(v) for v in vecs]

    def classify_relevance(self, prompt: str, model: str | None = None) -> dict:
        t0 = time.perf_counter()
        r = httpx.post(
            f"{settings.ollama_url.rstrip('/')}/api/chat",
            json={"model": model or settings.ollama_model, "stream": False, "format": "json",
                  "messages": [{"role": "user", "content": prompt}], "options": {"temperature": 0}},
            timeout=120,
        )
        r.raise_for_status()
        body = r.json()
        record(provider="ollama", model=model or settings.ollama_model, purpose="relevance",
               latency_ms=int((time.perf_counter() - t0) * 1000), input_tokens=body.get("prompt_eval_count", 0),
               output_tokens=body.get("eval_count", 0), prompt=prompt, output=body["message"]["content"])
        return json.loads(body["message"]["content"])


def get_relevance_backend(name: str) -> AIGateway:
    """name: "openai", "gemini" or "ollama". Fails loudly instead of falling back to the mock."""
    if name == "ollama":
        return OllamaGateway()
    if name == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is empty")
        return OpenAIGateway()
    if name == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is empty")
        return GeminiGateway()
    raise ValueError(f"Unknown backend {name!r}")


class _LocalEmbeddings(AIGateway):
    """Uses `base` for everything except embeddings, which come from local Ollama (EMBED_BACKEND=ollama)."""

    def __init__(self, base: AIGateway, embedder: AIGateway):
        self.base, self.embedder = base, embedder

    @property
    def embed_model_id(self) -> str:
        return self.embedder.embed_model_id

    def extract_requirements(self, pages):
        return self.base.extract_requirements(pages)

    def answer_question(self, question, passages):
        return self.base.answer_question(question, passages)

    def classify_relevance(self, prompt, model=None):
        return self.base.classify_relevance(prompt, model)

    def embed(self, texts, kind="document"):
        return self.embedder.embed(texts, kind)


def _base_gateway() -> AIGateway:
    choice = settings.ai_backend.lower()
    if choice == "auto":
        choice = "openai" if settings.openai_api_key else "gemini" if settings.gemini_api_key else "mock"
    if choice == "mock":
        return MockGateway()
    if choice in ("openai", "gemini"):
        return get_relevance_backend(choice)
    raise ValueError(f"Unknown AI_BACKEND {settings.ai_backend!r}")


def get_gateway() -> AIGateway:
    base = _base_gateway()
    return _LocalEmbeddings(base, OllamaGateway()) if settings.embed_backend == "ollama" else base
