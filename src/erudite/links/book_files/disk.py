"""Files in a directory on this machine, opened for reading only."""

import errno
import hashlib
import posixpath
import re
import zipfile
import zlib
from html.parser import HTMLParser
from stat import S_ISREG
from typing import TYPE_CHECKING, NamedTuple, override
from urllib.parse import unquote

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from erudite.pacts import (
    BookFileMetadata,
    DiskBookFilesProtocol,
    FileDTO,
    FileScanError,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from os import stat_result
    from pathlib import Path
    from xml.etree.ElementTree import Element

_DUBLIN_CORE = "{http://purl.org/dc/elements/1.1/}"
_ISBN10 = re.compile(r"\d{9}[\dX]")
_ISBN13 = re.compile(r"97[89]\d{10}")
_ISBN_PREFIX = re.compile(r"^(urn:)?isbn:", re.IGNORECASE)
_CONTAINER = "META-INF/container.xml"
_OCF = "{urn:oasis:names:tc:opendocument:xmlns:container}"
_OPF = "{http://www.idpf.org/2007/opf}"
# The pages that name a book are its first ones and its last: the title page,
# the copyright page, the colophon. A page of an EPUB may be a whole chapter.
_FIRST_PAGES = 5
_LAST_PAGES = 2
_PAGE_CHARS = 2000


def _nothing() -> BookFileMetadata:
    return BookFileMetadata(title="", authors=[], isbn10="", isbn13="")


def _squeeze(value: str | None) -> str:
    return " ".join((value or "").split())


def _digits(identifier: str) -> str:
    """`urn:isbn:978-0-552-13106-3` → `9780552131063`."""
    return re.sub(r"[\s-]", "", _ISBN_PREFIX.sub("", identifier.strip())).upper()


def _first_match(pattern: re.Pattern[str], identifiers: list[str]) -> str:
    return next((d for i in identifiers if pattern.fullmatch(d := _digits(i))), "")


def _xml(archive: zipfile.ZipFile, name: str) -> Element | None:
    try:
        data = archive.read(name)
    except KeyError:
        return None
    return ElementTree.fromstring(data)


def _package(archive: zipfile.ZipFile) -> tuple[str, Element] | None:
    """Return the name and the content of the package document.

    The container names it; it holds the metadata and the order of the pages.
    """
    if (container := _xml(archive, _CONTAINER)) is None:
        return None
    if (rootfile := container.find(f".//{_OCF}rootfile")) is None:
        return None
    name = rootfile.get("full-path", "")
    if (package := _xml(archive, name)) is None:
        return None
    return name, package


def _epub(path: Path) -> BookFileMetadata:
    with zipfile.ZipFile(path) as archive:
        found = _package(archive)
    if found is None:
        return _nothing()
    _name, package = found

    def texts(tag: str) -> list[str]:
        found = (_squeeze(node.text) for node in package.iter(_DUBLIN_CORE + tag))
        return [text for text in found if text]

    identifiers = texts("identifier")
    return BookFileMetadata(
        title=next(iter(texts("title")), ""),
        authors=texts("creator"),
        isbn10=_first_match(_ISBN10, identifiers),
        isbn13=_first_match(_ISBN13, identifiers),
    )


def _pdf_title(reader: PdfReader) -> str:
    if title := _squeeze(reader.metadata.title if reader.metadata else ""):
        return title
    # One top bookmark names the book; several name its chapters.
    top = [item for item in reader.outline if not isinstance(item, list)]
    return _squeeze(top[0].title) if len(top) == 1 else ""


def _pdf(path: Path) -> BookFileMetadata:
    reader = PdfReader(path)
    author = (reader.metadata.author if reader.metadata else "") or ""
    return BookFileMetadata(
        title=_pdf_title(reader),
        authors=[name for part in author.split(";") if (name := _squeeze(part))],
        isbn10="",
        isbn13="",
    )


class _Text(HTMLParser):
    """Collects the text of an HTML page, without its scripts and styles."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._unread = 0

    @override
    def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
        self._unread += tag in {"script", "style"}

    @override
    def handle_endtag(self, tag: str) -> None:
        self._unread -= tag in {"script", "style"}

    @override
    def handle_data(self, data: str) -> None:
        if not self._unread:
            self.parts.append(data)


def _ends[T](pages: Sequence[T]) -> list[T]:
    if len(pages) <= _FIRST_PAGES + _LAST_PAGES:
        return list(pages)
    return [*pages[:_FIRST_PAGES], *pages[-_LAST_PAGES:]]


def _epub_pages(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        if (found := _package(archive)) is None:
            return []
        name, package = found
        files = {i.get("id"): i.get("href", "") for i in package.iter(f"{_OPF}item")}
        # The spine puts the pages in reading order.
        spine = [
            files[ref.get("idref")]
            for ref in package.iter(f"{_OPF}itemref")
            if ref.get("idref") in files
        ]
        pages = []
        for href in _ends(spine):
            page = archive.read(posixpath.join(posixpath.dirname(name), unquote(href)))
            parser = _Text()
            parser.feed(page.decode(errors="replace"))
            pages.append(" ".join(parser.parts))
    return pages


def _pdf_pages(path: Path) -> list[str]:
    return [page.extract_text() for page in _ends(PdfReader(path).pages)]


class _Format(NamedTuple):
    details: Callable[[Path], BookFileMetadata]
    pages: Callable[[Path], list[str]]
    # What the parser raises for a damaged file, beyond the OSError of a failed read.
    damaged: tuple[type[Exception], ...]


_FORMATS = {
    ".epub": _Format(
        details=_epub,
        pages=_epub_pages,
        damaged=(
            KeyError,
            zipfile.BadZipFile,
            zlib.error,
            EOFError,
            ElementTree.ParseError,
            DefusedXmlException,
        ),
    ),
    ".pdf": _Format(
        details=_pdf,
        pages=_pdf_pages,
        damaged=(PyPdfError, ValueError, KeyError, TypeError),
    ),
}


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _status(path: Path) -> stat_result | None:
    try:
        return path.stat()
    except OSError as exc:
        # A deleted file, a dangling link or a link loop is no file to scan.
        if exc.errno in {errno.ENOENT, errno.ELOOP}:
            return None
        raise


def _files(directory: Path) -> list[FileDTO]:
    found = []
    for path in sorted(directory.resolve().rglob("*")):
        if (status := _status(path)) and S_ISREG(status.st_mode):
            file = FileDTO(path=path, size=status.st_size, modified=status.st_mtime_ns)
            found.append(file)
    return found


class DiskBookFiles(DiskBookFilesProtocol):
    @override
    def find(self, directory: Path) -> list[FileDTO]:
        if not directory.is_dir():
            msg = f"{directory}: not a directory."
            raise FileScanError(msg)
        try:
            return _files(directory)
        except OSError as exc:
            msg = f"{directory}: {exc}"
            raise FileScanError(msg) from exc

    @override
    def fingerprint(self, path: Path) -> str:
        try:
            return _sha256(path)
        except OSError as exc:
            msg = f"{path}: {exc}"
            raise FileScanError(msg) from exc

    @override
    def read(self, path: Path) -> BookFileMetadata:
        if (found := _FORMATS.get(path.suffix.lower())) is None:
            return _nothing()
        try:
            return found.details(path)
        except found.damaged:
            # A damaged file is still a file the user owns.
            return _nothing()
        except OSError as exc:
            msg = f"{path}: {exc}"
            raise FileScanError(msg) from exc

    @override
    def pages(self, path: Path) -> str:
        if (found := _FORMATS.get(path.suffix.lower())) is None:
            return ""
        # mypy rejects the tuple when it is built inside the `except` clause.
        unreadable: tuple[type[Exception], ...] = (*found.damaged, OSError)
        try:
            pages = found.pages(path)
        except unreadable:
            return ""
        return "\n\n".join(
            text for page in pages if (text := _squeeze(page)[:_PAGE_CHARS])
        )

    @override
    def exists(self, path: Path) -> bool:
        return path.is_file()
