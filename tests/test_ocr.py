"""A scanned page (an image with no text layer) is read with OCR; a normal page is not."""

import pymupdf

from fdtl.extract import extract


def _scanned_pdf(path, text: str) -> None:
    source = pymupdf.open()
    page = source.new_page(width=595, height=842)
    page.insert_text((60, 120), text, fontsize=20)
    image = page.get_pixmap(dpi=150).tobytes("png")
    scanned = pymupdf.open()
    scanned.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), stream=image)
    scanned.save(path)


def test_scanned_page_is_read_with_ocr(tmp_path):
    path = tmp_path / "scan.pdf"
    _scanned_pdf(path, "Weekly rest of 48 hours")
    [page] = extract(path)
    assert page.ocr
    assert "48 hours" in page.text.replace("  ", " ")


def test_page_with_a_text_layer_skips_ocr(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 120), "10.6 Weekly Rest An operator shall ensure the minimum weekly rest.", fontsize=11)
    path = tmp_path / "text.pdf"
    doc.save(path)
    [page] = extract(path)
    assert not page.ocr
    assert "10.6 Weekly Rest" in page.text
