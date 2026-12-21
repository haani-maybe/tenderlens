"""Single entry point for model calls. Swap implementations via settings."""
import json
import re

import httpx

from ..config import settings
from ..services.embeddings import normalize
from .prompts import DOCUMENT_EXPERIENCE_V1, DOCUMENT_FINANCIAL_V1, EXTRACT_V5, QA_V1, REWRITE_V1, SIMILAR_V1
from .usage import BudgetExceeded, check_budget, track


class AIGateway:
    embed_model_id = ""  # tags stored vectors so different models are never compared

    def extract_requirements(self, pages: list[str]) -> dict:
        raise NotImplementedError

    def answer_question(self, question: str, passages: list[dict]) -> dict:
        raise NotImplementedError

    def rewrite_question(self, question: str) -> str:
        """The question as search words in tender terms; "" when the backend cannot reword."""
        return ""

    def read_document(self, kind: str, pages: list[str]) -> dict:
        """Figures from a firm's own file. kind: "financial" -> {"turnover": [...]}, "experience" -> {"contracts": [...]}."""
        raise NotImplementedError

    def judge_similarity(self, requirement: str, contracts: list[str]) -> dict:
        """{"matches": [{"n": 1-based contract number, "similar": bool, "reason": str}]}"""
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


def _reading_prompt(kind: str, pages: list[str]) -> str:
    prompt = {"financial": DOCUMENT_FINANCIAL_V1, "experience": DOCUMENT_EXPERIENCE_V1}[kind]
    return prompt.replace("{document}", _document(pages))


def _similar_prompt(requirement: str, contracts: list[str]) -> str:
    listed = "\n".join(f"{i}. {c}" for i, c in enumerate(contracts, start=1))
    return SIMILAR_V1.replace("{requirement}", requirement).replace("{contracts}", listed)


class GeminiGateway(AIGateway):
    @property
    def embed_model_id(self) -> str:
        return f"gemini:{settings.embed_model}"

    URL ="https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def _call(self, model: str, prompt: str, purpose: str = "llm", private: bool = False) -> dict:
        """`private` keeps the prompt and answer out of the trace (a firm's own documents and contracts)."""
        check_budget()
        with track("gemini", model, purpose, None if private else prompt) as t:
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
            data = r.json()
            u = data.get("usageMetadata") or {}
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            t.usage(input_tokens=u.get("promptTokenCount", 0),
                    output_tokens=u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0),
                    reasoning_tokens=u.get("thoughtsTokenCount", 0), output=None if private else text)
        return json.loads(text)

    def read_document(self, kind: str, pages: list[str]) -> dict:
        return self._call(settings.gemini_reason_model, _reading_prompt(kind, pages), "document", private=True)

    def judge_similarity(self, requirement: str, contracts: list[str]) -> dict:
        return self._call(settings.gemini_reason_model, _similar_prompt(requirement, contracts), "similar", private=True)

    def extract_requirements(self, pages: list[str]) -> dict:
        prompt = EXTRACT_V5.replace("{document}", _document(pages))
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

    def rewrite_question(self, question: str) -> str:
        raw = self._call(settings.gemini_extract_model, REWRITE_V1.replace("{question}", question), "rewrite")
        return str(raw.get("query") or "")


    def classify_relevance(self, prompt: str, model: str | None = None) -> dict:
        return self._call(model or settings.gemini_extract_model, prompt, "relevance")

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        task ="RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"
        model = f"models/{settings.embed_model}"
        check_budget()
        with track("gemini", settings.embed_model, "embed") as t:
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/{model}:batchEmbedContents",
                headers={"x-goog-api-key": settings.gemini_api_key},
                json={"requests": [{"model": model, "content": {"parts": [{"text": x[:8000]}]}, "taskType": task,
                                    "outputDimensionality": 768} for x in texts]},
                timeout=60,
            )
            r.raise_for_status()
            t.usage()  # the embedding API reports no token count
        return [normalize(e["values"]) for e in r.json()["embeddings"]]


class OpenAIGateway(AIGateway):
    """OpenAI Chat Completions (JSON mode) and Embeddings. Also works with OpenAI-compatible servers via OPENAI_BASE_URL."""

    EMBED_DIMS = 768  # same width as the Gemini vectors; text-embedding-3 models support shortening

    @property
    def embed_model_id(self) -> str:
        return f"openai:{settings.openai_embed_model}"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {settings.openai_api_key}"}

    def _call(self, model: str, prompt: str, purpose: str = "llm", private: bool = False) -> dict:
        check_budget()
        body = {"model": model, "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"}}
        if model.startswith(("gpt-5", "gpt-6", "o1", "o3", "o4")):
            effort = {"extract": settings.openai_effort_extract, "qa": settings.openai_effort_qa,
                      "relevance": settings.openai_effort_relevance}.get(purpose)
            if effort:
                body["reasoning_effort"] = effort
        else:
            body["temperature"] = 0  # reasoning models only accept the default
        with track("openai", model, purpose, None if private else prompt) as t:
            r = httpx.post(f"{settings.openai_base_url.rstrip('/')}/chat/completions",
                           headers=self._headers(), json=body, timeout=120)
            r.raise_for_status()
            data = r.json()
            choice = data["choices"][0]
            u = data.get("usage") or {}
            # Tokens are billed even when the answer is truncated, so they are logged either way.
            t.usage(input_tokens=u.get("prompt_tokens", 0), output_tokens=u.get("completion_tokens", 0),
                    reasoning_tokens=(u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
                    output=None if private else choice["message"].get("content"))
            truncated = choice.get("finish_reason") == "length"
            if truncated:
                t.fail("truncated")
        if truncated:
            raise ValueError("OpenAI response was truncated")
        return json.loads(choice["message"]["content"])

    def read_document(self, kind: str, pages: list[str]) -> dict:
        return self._call(settings.openai_reason_model, _reading_prompt(kind, pages), "document", private=True)

    def judge_similarity(self, requirement: str, contracts: list[str]) -> dict:
        return self._call(settings.openai_reason_model, _similar_prompt(requirement, contracts), "similar", private=True)

    def extract_requirements(self, pages: list[str]) -> dict:
        prompt = EXTRACT_V5.replace("{document}", _document(pages))
        try:
            return self._call(settings.openai_extract_model, prompt, "extract")
        except BudgetExceeded:
            raise
        except (ValueError, KeyError, httpx.HTTPError):
            return self._call(settings.openai_reason_model, prompt, "extract")

    def rewrite_question(self, question: str) -> str:
        raw = self._call(settings.openai_qa_model, REWRITE_V1.replace("{question}", question), "rewrite")
        return str(raw.get("query") or "")

    def answer_question(self, question: str, passages: list[dict]) -> dict:
        prompt = QA_V1.replace("{question}", question).replace("{passages}", _passages(passages))
        return self._call(settings.openai_qa_model, prompt, "qa")

    def classify_relevance(self, prompt: str, model: str | None = None) -> dict:
        return self._call(model or settings.openai_extract_model, prompt, "relevance")

    def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        # OpenAI embeddings take no query/document task type, so `kind` is unused.
        check_budget()
        with track("openai", settings.openai_embed_model, "embed", "\n---\n".join(texts)) as t:
            r = httpx.post(
                f"{settings.openai_base_url.rstrip('/')}/embeddings",
                headers=self._headers(),
                json={"model": settings.openai_embed_model, "input": [x[:8000] for x in texts],
                      "dimensions": self.EMBED_DIMS},
                timeout=60,
            )
            r.raise_for_status()
            body = r.json()
            t.usage(input_tokens=(body.get("usage") or {}).get("prompt_tokens", 0))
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

    def read_document(self, kind: str, pages: list[str]) -> dict:
        found = []
        for i, text in enumerate(pages, start=1):
            for line in (ln.strip() for ln in text.splitlines()):
                m, year = re.search(_NUM, line, re.I), re.search(r"\b(20\d\d)\b", line)
                if kind == "financial" and m and year and "turnover" in line.lower():
                    found.append({"year": year.group(1), "amount_pkr": _amount(m), "quote": line, "page": i})
                elif kind == "experience" and line.lower().startswith("contract:"):
                    found.append({"title": line.split(":", 1)[1].split(",")[0].strip(), "quote": line, "page": i,
                                  "value_pkr": _amount(m) if m else None, "year": year.group(1) if year else None})
        return {"turnover" if kind == "financial" else "contracts": found}

    def judge_similarity(self, requirement: str, contracts: list[str]) -> dict:
        """Similar = shares a word of four or more letters with the requirement (offline stand-in)."""
        words = lambda s: set(re.findall(r"[a-z]{4,}", s.lower())) - {"supply", "contract", "contracts", "similar"}  # noqa: E731
        out = []
        for n, c in enumerate(contracts, start=1):
            shared = words(requirement) & words(c)
            out.append({"n": n, "similar": bool(shared),
                        "reason": f"Shares: {', '.join(sorted(shared))}." if shared else "No shared words."})
        return {"matches": out}

    def extract_requirements(self, pages: list[str]) -> dict:
        out: dict = {"required_documents": [], "criteria": [], "bid_security_forms": [], "evaluation_criteria": [],
                     "citations": {}}
        for i, text in enumerate(pages, start=1):
            for line in (ln.strip() for ln in text.splitlines()):
                low = line.lower()
                m = re.search(_NUM, line, re.I)
                d = re.search(r"(?:closing|deadline|last date)[^\d]*(\d{4}-\d{2}-\d{2})", low)
                if d:
                    out["closing_date"] = d.group(1)
                    out["citations"]["closing_date"] = {"quote": line, "page": i}
                p = re.search(r"pre-?bid[^\d]*(\d{4}-\d{2}-\d{2})", low)
                if p:
                    out["pre_bid_meeting_date"] = p.group(1)
                    out["citations"]["pre_bid_meeting_date"] = {"quote": line, "page": i}
                if "marks" in low:
                    out["evaluation_criteria"].append({"text": line, "quote": line, "page": i})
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
                                            "page": i, "years": int(y.group(1)) if y else None,
                                            "general_experience": "experience in " not in low})
                elif "epads" in low and "regist" in low:
                    out["criteria"].append({"type": "epads_registration", "text": line, "quote": line, "page": i})
                elif "active taxpayer" in low:
                    out["criteria"].append({"type": "atl_status", "text": line, "quote": line, "page": i})
                elif "bid security" in low and m:
                    out["bid_security_amount_pkr"] = _amount(m)
                    out["citations"]["bid_security_amount_pkr"] = {"quote": line, "page": i}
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
        with track("ollama", settings.ollama_embed_model, "embed") as tr:
            r = httpx.post(
                f"{settings.ollama_url.rstrip('/')}/api/embed",
                json={"model": settings.ollama_embed_model, "input": [x[:8000] for x in texts]},
                timeout=120,
            )
            r.raise_for_status()
            tr.usage(input_tokens=r.json().get("prompt_eval_count", 0))
        vecs = r.json()["embeddings"]
        if len(vecs) != len(texts):
            raise ValueError("Ollama returned the wrong number of embeddings")
        return [normalize(v) for v in vecs]

    def classify_relevance(self, prompt: str, model: str | None = None) -> dict:
        with track("ollama", model or settings.ollama_model, "relevance", prompt) as tr:
            r = httpx.post(
                f"{settings.ollama_url.rstrip('/')}/api/chat",
                json={"model": model or settings.ollama_model, "stream": False, "format": "json",
                      "messages": [{"role": "user", "content": prompt}], "options": {"temperature": 0}},
                timeout=120,
            )
            r.raise_for_status()
            body = r.json()
            tr.usage(input_tokens=body.get("prompt_eval_count", 0), output_tokens=body.get("eval_count", 0),
                     output=body["message"]["content"])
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

    def rewrite_question(self, question):
        return self.base.rewrite_question(question)

    def classify_relevance(self, prompt, model=None):
        return self.base.classify_relevance(prompt, model)

    def read_document(self, kind, pages):
        return self.base.read_document(kind, pages)

    def judge_similarity(self, requirement, contracts):
        return self.base.judge_similarity(requirement, contracts)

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
