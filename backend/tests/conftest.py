import pytest


@pytest.fixture(autouse=True)
def rank_short_documents(monkeypatch):
    """Test documents are a few lines long, so Q&A would send them whole and never rank them. Rank them anyway."""
    from app.services import qa
    monkeypatch.setattr(qa, "WHOLE_DOCUMENT_CHARS", 0)
