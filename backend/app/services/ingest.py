from urllib.parse import urlparse

import httpx

ALLOWED_HOSTS = {"epms.ppra.gov.pk", "ppra.gov.pk", "www.ppra.gov.pk", "ppra.org.pk", "www.ppra.org.pk"}
MAX_BYTES = 60 * 1024 * 1024


def check_url(url: str) -> None:
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
        raise ValueError("pdf_url must be an https PPRA address")


def fetch_pdf(url: str) -> bytes:
    """Download a tender PDF from an allowed PPRA host (no redirects, size-capped)."""
    check_url(url)
    buf = bytearray()
    with httpx.stream("GET", url, timeout=60, follow_redirects=False,
                      headers={"User-Agent": "TenderLens/0.1"}) as r:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            buf += chunk
            if len(buf) > MAX_BYTES:
                raise ValueError("Tender document is too large")
    if not buf.startswith(b"%PDF"):
        raise ValueError("Downloaded file is not a PDF")
    return bytes(buf)
