"""CI-runnable regression tests for DEF-ING-05: bounded PDF text extraction via BoundedText().

Test type: Unit tests using deterministic in-memory PDFs and streaming PdfReader doubles (no external services).
"""

from __future__ import annotations

import io
from unittest.mock import patch

import pytest

pypdf = pytest.importorskip("pypdf", reason="pypdf not installed in minimal CI environment")
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from ingestion import upload_limits
from ingestion.adapters import document_pdf_adapter
from ingestion.adapters.document_pdf_adapter import DocumentPdfAdapter
from ingestion.upload_limits import DocumentLimitExceeded


def _build_pdf_bytes(page_texts: list[str], title: str | None = None) -> bytes:
    """Create a real, valid multi-page PDF with extractable text using pypdf."""
    writer = PdfWriter()
    if title is not None:
        writer.add_metadata({"/Title": title})

    for text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1"))
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        resources = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            }
        )
        page[NameObject("/Resources")] = resources
        page[NameObject("/Contents")] = writer._add_object(stream)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_pdf_extract_and_extract_from_path_preserve_contract(tmp_path):
    pdf_bytes = _build_pdf_bytes(["First page alpha", "Second page beta"], title="Sample Report")
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(pdf_bytes)

    mem_result = DocumentPdfAdapter.extract(pdf_bytes, "sample.pdf")
    path_result = DocumentPdfAdapter.extract_from_path(str(pdf_path), "sample.pdf")

    for res in (mem_result, path_result):
        assert res["format"] == "pdf"
        assert res["filename"] == "sample.pdf"
        assert res["content"]["page_count"] == 2
        assert "First page alpha" in res["content"]["text"]
        assert "Second page beta" in res["content"]["text"]
        assert "Sample Report" in str(res["content"]["metadata"])

    assert mem_result["content"]["text"] == path_result["content"]["text"]


def test_pdf_adapter_rejects_empty_and_corrupt_inputs(tmp_path):
    with pytest.raises(ValueError, match="Empty PDF"):
        DocumentPdfAdapter.extract(b"", "empty.pdf")

    with pytest.raises(ValueError, match="File path is required"):
        DocumentPdfAdapter.extract_from_path("", "missing.pdf")

    with pytest.raises(ValueError, match="Failed to parse PDF"):
        DocumentPdfAdapter.extract(b"%PDF-1.4\ncorrupt", "corrupt.pdf")

    corrupt_path = tmp_path / "corrupt.pdf"
    corrupt_path.write_bytes(b"%PDF-1.4\ncorrupt")
    with pytest.raises(ValueError, match="Failed to parse PDF"):
        DocumentPdfAdapter.extract_from_path(str(corrupt_path), "corrupt.pdf")


def test_pdf_bounded_extraction_enforces_limit_incrementally(tmp_path, monkeypatch):
    """Verify oversized PDFs abort early via BoundedText() without buffering all pages."""
    monkeypatch.setattr(upload_limits, "MAX_DOCUMENT_BYTES", 100)
    calls = {"count": 0}

    class _FakePage:
        def __init__(self, payload: str):
            self._payload = payload

        def extract_text(self) -> str:
            calls["count"] += 1
            return self._payload

    class _FakeReader:
        metadata = {}

        def __init__(self, _stream):
            self.pages = [_FakePage("A" * 60), _FakePage("B" * 60), _FakePage("C" * 60)]

    dummy_path = tmp_path / "large.pdf"
    dummy_path.write_bytes(b"%PDF-1.4")

    with patch.object(document_pdf_adapter, "PdfReader", _FakeReader):
        with pytest.raises(DocumentLimitExceeded):
            DocumentPdfAdapter.extract(b"%PDF-1.4", "large.pdf")
        assert calls["count"] == 2, "extract() should stop on page 2 instead of reading page 3"

        calls["count"] = 0
        with pytest.raises(DocumentLimitExceeded):
            DocumentPdfAdapter.extract_from_path(str(dummy_path), "large.pdf")
        assert calls["count"] == 2, "extract_from_path() should stop on page 2 instead of reading page 3"


def test_pdf_bounded_extraction_exact_1mib_limit_succeeds(tmp_path):
    """Verify text exactly matching MAX_DOCUMENT_BYTES succeeds in both extract() and extract_from_path()."""
    exact_size = upload_limits.MAX_DOCUMENT_BYTES
    half = exact_size // 2
    remainder = exact_size - half - 1  # account for single '\n' separator between pages

    class _ExactPage:
        def __init__(self, payload: str):
            self._payload = payload

        def extract_text(self) -> str:
            return self._payload

    class _ExactReader:
        metadata = {}

        def __init__(self, _stream):
            self.pages = [_ExactPage("X" * half), _ExactPage("Y" * remainder)]

    dummy_path = tmp_path / "exact_1mib.pdf"
    dummy_path.write_bytes(b"%PDF-1.4")

    with patch.object(document_pdf_adapter, "PdfReader", _ExactReader):
        res_mem = DocumentPdfAdapter.extract(b"%PDF-1.4", "exact_1mib.pdf")
        res_path = DocumentPdfAdapter.extract_from_path(str(dummy_path), "exact_1mib.pdf")

    assert len(res_mem["content"]["text"]) == exact_size
    assert len(res_path["content"]["text"]) == exact_size
    assert res_mem["content"]["page_count"] == 2
    assert res_path["content"]["page_count"] == 2
