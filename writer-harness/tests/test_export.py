"""Tests for harness.export."""

import io
from harness.export import to_txt, to_docx, to_pdf
from docx import Document


class TestToTxt:
    def test_returns_bytes(self):
        result = to_txt("hello world")
        assert isinstance(result, bytes)
        assert result == b"hello world"

    def test_utf8_encoding(self):
        result = to_txt("caf\u00e9")
        assert result == "caf\u00e9".encode("utf-8")


class TestToDocx:
    def test_returns_bytes(self):
        result = to_docx("Some text here.")
        assert isinstance(result, bytes)
        assert len(result) > 0

    def test_valid_docx(self):
        data = to_docx("Paragraph one.\n\nParagraph two.")
        doc = Document(io.BytesIO(data))
        texts = [p.text for p in doc.paragraphs]
        assert "Paragraph one." in texts
        assert "Paragraph two." in texts

    def test_title_added(self):
        data = to_docx("Body text.", title="My Title")
        doc = Document(io.BytesIO(data))
        assert doc.paragraphs[0].text == "My Title"


class TestToPdf:
    def test_returns_bytes(self):
        result = to_pdf("Some text here.")
        assert isinstance(result, bytes)
        assert len(result) > 0

    def test_pdf_header(self):
        result = to_pdf("Hello")
        assert result[:5] == b"%PDF-"

    def test_special_characters(self):
        result = to_pdf("5 > 3 & 2 < 4")
        assert result[:5] == b"%PDF-"
