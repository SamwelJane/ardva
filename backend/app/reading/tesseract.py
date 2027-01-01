"""Runs Tesseract on a scanned page image and returns its word list (TSV).

Tesseract reads printed and clearly written text well and handwriting poorly;
its output is only a proposal (see app.domain.page_reading). The engine and its
version are recorded with every page so a reader can see what proposed what.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/tiff": ".tif"}


class ReaderUnavailable(RuntimeError):
    pass


class TesseractReader:
    def __init__(self, binary: str | None = None, lang: str = "eng", timeout: int = 120) -> None:
        self.binary = binary or os.environ.get("ARDVA_TESSERACT", "") or shutil.which("tesseract") or "tesseract"
        self.lang = lang
        self.timeout = timeout
        self._version: str | None = None

    @property
    def engine(self) -> str:
        if self._version is None:
            try:
                out = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=20)
                first = (out.stdout or out.stderr).splitlines()[0] if (out.stdout or out.stderr) else ""
                self._version = first.strip() or "tesseract"
            except (OSError, subprocess.SubprocessError) as exc:
                raise ReaderUnavailable(f"The text reader is not installed: {exc}") from exc
        return self._version

    def identify(self, data: bytes, content_type: str) -> str:
        """The words of the page read as blocks of text: better for the printed head of a form than the row-by-row
        reading, which is made for the lines of the table."""
        return self.read(data, content_type, mode="4")

    def read(self, data: bytes, content_type: str, mode: str = "6") -> str:
        suffix = IMAGE_TYPES.get(content_type)
        if suffix is None:
            raise ValueError("Only PNG, JPEG and TIFF page images can be read. Scan the page as an image.")
        with tempfile.TemporaryDirectory(prefix="ardva-page-") as tmp:
            path = os.path.join(tmp, "page" + suffix)
            with open(path, "wb") as f:
                f.write(data)
            try:
                out = subprocess.run([self.binary, path, "stdout", "-l", self.lang, "--psm", mode, "tsv"],
                                     capture_output=True, text=True, timeout=self.timeout)
            except FileNotFoundError as exc:
                raise ReaderUnavailable("The text reader is not installed.") from exc
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Reading the page took too long. Transcribe it from the image.") from exc
            if out.returncode != 0:
                raise ValueError(f"The page could not be read: {out.stderr.strip()[:300]}")
            return out.stdout
