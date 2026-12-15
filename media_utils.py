"""Shared media MIME-signature detection and Gemini byte/file attachment helpers."""

import mimetypes
import os
import time
import zipfile
from pathlib import Path

from patch_llm_retry import parse_retry_delay


def detect_mime_type(path: Path, original_filename: str | None = None) -> str:
    """Detect MIME type from file signature (magic bytes) before falling back to filename."""
    try:
        with path.open("rb") as f:
            header = f.read(64)
    except OSError:
        header = b""

    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12]
        if brand == b"qt  ":
            return "video/quicktime"
        return "video/mp4"
    if header.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as zf:
                if "word/document.xml" in zf.namelist():
                    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        except Exception:
            pass

    guess_target = original_filename or path.name
    guessed, _ = mimetypes.guess_type(guess_target)
    if guessed:
        return guessed

    try:
        path.read_bytes().decode("utf-8")
        return "text/plain"
    except Exception:
        return "application/octet-stream"


def _gemini_model_id() -> str:
    raw = (os.getenv("MODEL") or "gemini-3.5-flash-lite").strip()
    return raw.removeprefix("gemini/")


def inspect_media_file(file_path: str, prompt: str, original_filename: str | None = None) -> str:
    """Attach real media bytes to Gemini (inline Part or Files API) and return its response."""
    p = Path(file_path).expanduser().resolve()
    if not p.is_file():
        return f"File not found: {p}"

    mime = detect_mime_type(p, original_filename=original_filename)

    if mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        try:
            import docx
            doc = docx.Document(str(p))
            return "\n".join(para.text for para in doc.paragraphs if para.text)
        except Exception as e:
            return f"Error reading DOCX: {e}"

    if mime == "text/plain":
        try:
            return p.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            return f"Error reading text file: {e}"

    from google import genai
    from google.genai import types

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return "Error inspecting media: GEMINI_API_KEY is not set."

    client = genai.Client(api_key=api_key)
    model_id = _gemini_model_id()
    size_bytes = p.stat().st_size

    uploaded_file = None
    try:
        if size_bytes <= 15 * 1024 * 1024:
            part = types.Part.from_bytes(data=p.read_bytes(), mime_type=mime)
        else:
            uploaded_file = client.files.upload(file=str(p), config={"mime_type": mime})
            while getattr(getattr(uploaded_file, "state", None), "name", None) == "PROCESSING":
                time.sleep(2)
                uploaded_file = client.files.get(name=uploaded_file.name)
            part = uploaded_file

        max_retries = 4
        for attempt in range(max_retries):
            try:
                resp = client.models.generate_content(
                    model=model_id,
                    contents=[part, prompt],
                )
                return (resp.text or "").strip()
            except Exception as e:
                err_str = str(e)
                is_retryable = any(
                    tok in err_str.lower()
                    for tok in ("429", "resource_exhausted", "503", "unavailable", "rate limit", "quota", "connection")
                )
                if is_retryable and attempt < max_retries - 1:
                    delay = parse_retry_delay(err_str)
                    if delay < 0:
                        raise
                    time.sleep(delay)
                else:
                    return f"Error inspecting media ({mime}): {e}"
    finally:
        if uploaded_file is not None:
            try:
                client.files.delete(name=uploaded_file.name)
            except Exception:
                pass
    return f"Error inspecting media ({mime}): retries exhausted"
