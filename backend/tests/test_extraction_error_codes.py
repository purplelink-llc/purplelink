"""A failed extraction reports why (scanned, password, damaged, not a PDF), so the status page can say what to do."""
import pytest

from latextools import papercheck as pc

PDF = b"%PDF-1.4\n" + b"x" * 100


class PdfminerException(Exception):
    pass


class PDFPasswordIncorrect(Exception):
    pass


class PDFSyntaxError(Exception):
    pass


class PSEOF(Exception):
    pass


def _wrapped(inner, outer=PdfminerException):
    try:
        try:
            raise inner
        except Exception as e:
            raise outer(str(e)) from e
    except Exception as e:
        return e


def test_scanned_pdf():
    assert pc.extraction_error_code(pc.PaperExtractionError("no text"), PDF) == "extraction_failed:scanned"


def test_password_protected_pdf():
    assert pc.extraction_error_code(_wrapped(PDFPasswordIncorrect()), PDF) == "extraction_failed:password"


@pytest.mark.parametrize("inner", [PDFSyntaxError("No /Root object"), PSEOF("Unexpected EOF")])
def test_truncated_or_damaged_pdf(inner):
    assert pc.extraction_error_code(_wrapped(inner), PDF) == "extraction_failed:damaged"


@pytest.mark.parametrize("data,kind", [
    (b"PK\x03\x04rest", "zip"), (b"\xd0\xcf\x11\xe0rest", "doc"), (b"\x89PNG\r\n", "image"),
    (b"\xff\xd8\xff\xe0", "image"), (b"  <!DOCTYPE html><html>", "web"), (b"<html><body>", "web"),
    (b"just some text", "other"), (b"", "other"),
])
def test_not_a_pdf_names_what_it_is(data, kind):
    assert pc.extraction_error_code(PdfminerException("x"), data) == f"extraction_failed:not_pdf_{kind}"


def test_a_pdf_header_later_in_the_first_kilobyte_still_counts_as_pdf():
    # some producers put a few bytes of junk before the header
    assert pc.extraction_error_code(pc.PaperExtractionError("x"), b"\n\n" + PDF) == "extraction_failed:scanned"


def test_unknown_failure_keeps_the_old_form():
    assert pc.extraction_error_code(ValueError("boom"), PDF) == "extraction_failed: ValueError"
