"""Regression tests for security fixes.

Covers the forged 'null' CORS origin, unbounded document length, unbounded PDF
page counts, and the upload checks that were already in place.
"""

import time

import pytest
from fastapi import HTTPException

import app as exam_app
import ocr_service


def test_comparison_parsing_still_works_and_does_not_hang_on_long_input():
    text = (
        "Photosynthesis vs Respiration. "
        "difference between Mitosis and Meiosis. "
        "compare LSTM with GRU."
    )
    found = exam_app.find_comparisons(text)
    assert any("Photosynthesis vs Respiration" in item for item in found)
    assert any("Mitosis vs Meiosis" in item for item in found)
    assert any("LSTM vs GRU" in item for item in found)

    # Guard only: bounded patterns must stay fast even on a very long document.
    payload = "A" + "a " * 8000
    started = time.perf_counter()
    exam_app.find_comparisons(payload)
    assert time.perf_counter() - started < 1.0


def test_default_cors_never_allows_null_or_wildcard():
    assert "null" not in exam_app.allow_origins
    assert "*" not in exam_app.allow_origins


def test_unsafe_cors_origin_is_rejected(monkeypatch):
    monkeypatch.setenv("EXAM_ALLOWED_ORIGINS", "https://example.com, null")
    with pytest.raises(RuntimeError, match="Refusing unsafe CORS origins"):
        exam_app.configured_origins()


def test_upload_rejects_mismatched_magic_bytes():
    with pytest.raises(HTTPException) as error:
        exam_app.validate_upload("fake.pdf", b"not a pdf at all")
    assert error.value.status_code == 400


def test_upload_accepts_plain_text_without_magic():
    exam_app.validate_upload("notes.txt", b"A sentence about photosynthesis.")


def test_text_length_is_capped():
    assert exam_app.MAX_TEXT_CHARS == 500_000


def test_pdf_page_count_is_capped(monkeypatch):
    class FakePage:
        def extract_text(self, layout=True):
            return "Some text here."

    class FakePdf:
        pages = [FakePage()] * (ocr_service.MAX_PDF_PAGES + 1)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(ocr_service.pdfplumber, "open", lambda _: FakePdf())
    with pytest.raises(ValueError, match="more than 100 pages"):
        ocr_service.extract_from_pdf(b"%PDF-1.4 fake")
