import zipfile
from pathlib import Path

from media_utils import detect_mime_type


def test_detect_mime_type_from_magic_bytes_ignoring_wrong_extension(tmp_path: Path):
    # Simulates web_app.py renaming an uploaded PNG to <uuid>.jpg or .bin
    png_as_jpg = tmp_path / "abc123.jpg"
    png_as_jpg.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    assert detect_mime_type(png_as_jpg) == "image/png"

    jpg_no_ext = tmp_path / "abc123"
    jpg_no_ext.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF")
    assert detect_mime_type(jpg_no_ext) == "image/jpeg"

    pdf_wrong_ext = tmp_path / "upload.bin"
    pdf_wrong_ext.write_bytes(b"%PDF-1.7\n")
    assert detect_mime_type(pdf_wrong_ext) == "application/pdf"

    mp4_wrong_ext = tmp_path / "clip.bin"
    mp4_wrong_ext.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00")
    assert detect_mime_type(mp4_wrong_ext) == "video/mp4"

    docx_path = tmp_path / "doc.bin"
    with zipfile.ZipFile(docx_path, "w") as zf:
        zf.writestr("word/document.xml", "<w:document/>")
    assert (
        detect_mime_type(docx_path)
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    txt_path = tmp_path / "plain.txt"
    txt_path.write_text("Claim: Water boils at 100C.", encoding="utf-8")
    assert detect_mime_type(txt_path) == "text/plain"
