import fitz  # PyMuPDF


def parse_pdf(path: str) -> list[str]:
    """Return page texts (index 0 = page 1). Docling/OCR slot in here later."""
    with fitz.open(path) as doc:
        return [page.get_text() for page in doc]
