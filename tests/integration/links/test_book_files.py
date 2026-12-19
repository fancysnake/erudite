import hashlib
import zipfile
from pathlib import Path

import pytest

from erudite.links.book_files.disk import DiskBookFiles
from erudite.pacts import FileDTO, FileScanError
from tests.book_files import (
    add_package,
    container_xml,
    damage_epub,
    package_xml,
    write_deflated_epub,
    write_epub,
    write_epub_pages,
    write_pdf,
    write_text_pdf,
)

NOTHING = {"title": "", "authors": [], "isbn10": "", "isbn13": ""}


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file(path):
    stat = path.stat()
    return FileDTO(path=path, size=stat.st_size, modified=stat.st_mtime_ns)


def test_find_returns_every_file_below_the_directory_in_path_order(tmp_path):
    (tmp_path / "shelf").mkdir()
    mort = write_epub(tmp_path / "shelf" / "mort.EPUB", title="Mort")
    dune = write_pdf(tmp_path / "dune.pdf", Title="Dune")
    cover = tmp_path / "cover.png"
    cover.write_bytes(b"not a book")
    (tmp_path / "folder.pdf").mkdir()

    found = DiskBookFiles().find(tmp_path)

    assert found == [_file(cover), _file(dune), _file(mort)]
    assert found[0].size == len(b"not a book")


def test_find_opens_no_file(tmp_path):
    mort = write_epub(tmp_path / "mort.epub", title="Mort")
    stamp = _file(mort)
    mort.chmod(0)

    assert DiskBookFiles().find(tmp_path) == [stamp]


def test_find_returns_absolute_paths(tmp_path, monkeypatch):
    mort = write_epub(tmp_path / "mort.epub", title="Mort")
    monkeypatch.chdir(tmp_path)

    assert [file.path for file in DiskBookFiles().find(Path())] == [mort]


def test_find_skips_a_file_deleted_during_the_walk(tmp_path, monkeypatch):
    mort = write_epub(tmp_path / "mort.epub", title="Mort")
    dune = write_pdf(tmp_path / "dune.pdf", Title="Dune")
    stamp = _file(mort)
    stat = Path.stat

    def delete_then_stat(path, **options):
        if path == dune:
            dune.unlink(missing_ok=True)
        return stat(path, **options)

    monkeypatch.setattr(Path, "stat", delete_then_stat)

    assert DiskBookFiles().find(tmp_path) == [stamp]


def test_find_skips_a_link_that_leads_to_no_file(tmp_path):
    (tmp_path / "dangling.epub").symlink_to("missing.epub")
    (tmp_path / "loop.epub").symlink_to("loop.epub")

    assert not DiskBookFiles().find(tmp_path)


def test_find_reports_a_file_it_cannot_look_at(tmp_path, request):
    shelf = tmp_path / "shelf"
    shelf.mkdir()
    write_epub(shelf / "mort.epub", title="Mort")
    shelf.chmod(0o400)
    request.addfinalizer(lambda: shelf.chmod(0o700))

    with pytest.raises(FileScanError, match="Permission denied"):
        DiskBookFiles().find(shelf)


def test_find_rejects_a_path_that_is_no_directory(tmp_path):
    with pytest.raises(FileScanError, match=r"missing: not a directory\.$"):
        DiskBookFiles().find(tmp_path / "missing")


def test_fingerprint_is_the_sha256_of_the_content(tmp_path):
    mort = write_epub(tmp_path / "mort.epub", title="Mort")

    assert DiskBookFiles().fingerprint(mort) == _hash(mort)


def test_fingerprint_reports_a_file_it_cannot_open(tmp_path):
    mort = write_epub(tmp_path / "mort.epub", title="Mort")
    mort.chmod(0)

    with pytest.raises(FileScanError, match="Permission denied"):
        DiskBookFiles().fingerprint(mort)


def test_an_epub_gives_its_title_authors_and_isbn(tmp_path):
    path = write_epub(
        tmp_path / "omens.epub",
        title="Good  Omens",
        creators=["Terry Pratchett", " ", "Neil Gaiman"],
        identifiers=["urn:uuid:1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed", "0-552-13703-0"],
    )

    assert DiskBookFiles().read(path) == {
        "title": "Good Omens",
        "authors": ["Terry Pratchett", "Neil Gaiman"],
        "isbn10": "0552137030",
        "isbn13": "",
    }


@pytest.mark.parametrize(
    ("identifier", "isbns"),
    (
        ("urn:isbn:978-0-552-13106-3", {"isbn13": "9780552131063"}),
        ("ISBN:055213106x", {"isbn10": "055213106X"}),
        (" 978 0552131063 ", {"isbn13": "9780552131063"}),
        ("1234567890123", {}),
        ("urn:uuid:1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed", {}),
        ("B000FC1PJI", {}),
    ),
)
def test_an_epub_identifier_counts_only_when_it_is_an_isbn(
    tmp_path, *, identifier, isbns
):
    path = write_epub(tmp_path / "mort.epub", identifiers=[identifier])

    assert DiskBookFiles().read(path) == NOTHING | isbns


def test_an_epub_without_a_package_document_gives_nothing(tmp_path):
    path = write_epub(tmp_path / "mort.epub", package=None)

    assert DiskBookFiles().read(path) == NOTHING


@pytest.mark.parametrize("content", (b"not a zip archive", b"%PDF-1.7 not a pdf"))
@pytest.mark.parametrize("suffix", (".epub", ".pdf"))
def test_a_damaged_file_gives_nothing(tmp_path, *, content, suffix):
    path = tmp_path / f"mort{suffix}"
    path.write_bytes(content)

    assert DiskBookFiles().read(path) == NOTHING


@pytest.mark.parametrize("member", ("META-INF/container.xml", "book.opf"))
def test_an_epub_with_damaged_compressed_data_gives_nothing(tmp_path, *, member):
    path = damage_epub(write_deflated_epub(tmp_path / "mort.epub"), member=member)

    assert DiskBookFiles().read(path) == NOTHING


@pytest.mark.parametrize("keep", (20, 200, -40))
def test_a_truncated_epub_gives_nothing(tmp_path, *, keep):
    path = write_deflated_epub(tmp_path / "mort.epub")
    path.write_bytes(path.read_bytes()[:keep])

    assert DiskBookFiles().read(path) == NOTHING


@pytest.mark.parametrize("keep", (20, 400, -40))
def test_a_truncated_pdf_gives_nothing(tmp_path, *, keep):
    path = write_pdf(tmp_path / "mort.pdf", Title="Mort", bookmarks=["Mort"])
    path.write_bytes(path.read_bytes()[:keep])

    assert DiskBookFiles().read(path) == NOTHING


@pytest.mark.parametrize(
    "package",
    ("<package><metadata>", '<!DOCTYPE p [<!ENTITY a "aaaa">]><package>&a;</package>'),
)
def test_an_epub_with_a_bad_package_document_gives_nothing(tmp_path, *, package):
    path = write_epub(tmp_path / "mort.epub", package=None)
    add_package(path, "book.opf", xml=package)

    assert DiskBookFiles().read(path) == NOTHING


def test_an_epub_takes_the_package_document_its_container_names(tmp_path):
    path = write_epub(tmp_path / "mort.epub", package=None)
    add_package(path, "a.opf", xml=package_xml(title="Decoy"), declared=False)
    add_package(path, "b.opf", xml=package_xml(title="Mort"))

    assert DiskBookFiles().read(path) == NOTHING | {"title": "Mort"}


def test_an_epub_whose_package_document_is_not_named_gives_nothing(tmp_path):
    path = write_epub(tmp_path / "mort.epub", package=None)
    add_package(path, "book.opf", xml=package_xml(title="Mort"), declared=False)

    assert DiskBookFiles().read(path) == NOTHING


def test_an_epub_whose_container_names_a_missing_file_gives_nothing(tmp_path):
    path = write_epub(tmp_path / "mort.epub", package=None)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("META-INF/container.xml", container_xml("missing.opf"))

    assert DiskBookFiles().read(path) == NOTHING


def test_an_epub_whose_container_names_no_package_document_gives_nothing(tmp_path):
    path = write_epub(tmp_path / "mort.epub", package=None)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"/>',
        )

    assert DiskBookFiles().read(path) == NOTHING


def test_a_file_of_another_format_gives_nothing_and_is_not_opened(tmp_path):
    assert DiskBookFiles().read(tmp_path / "missing.zip") == NOTHING


@pytest.mark.parametrize("suffix", (".epub", ".pdf"))
def test_read_reports_a_file_that_is_gone(tmp_path, *, suffix):
    with pytest.raises(FileScanError, match=r"mort\.\w+: .*No such file"):
        DiskBookFiles().read(tmp_path / f"mort{suffix}")


def test_every_unreadable_file_gives_its_own_empty_result(tmp_path):
    first = DiskBookFiles().read(write_epub(tmp_path / "a.epub", package=None))
    first["authors"].append("Terry Pratchett")

    assert (
        DiskBookFiles().read(write_epub(tmp_path / "b.epub", package=None)) == NOTHING
    )


def test_a_pdf_gives_its_title_and_author_tags(tmp_path):
    path = write_pdf(
        tmp_path / "omens.pdf",
        Title=" Good Omens ",
        Author="Terry Pratchett; Neil Gaiman",
        Creator="LaTeX with hyperref",
        bookmarks=["Not the title"],
    )

    assert DiskBookFiles().read(path) == {
        "title": "Good Omens",
        "authors": ["Terry Pratchett", "Neil Gaiman"],
        "isbn10": "",
        "isbn13": "",
    }


@pytest.mark.parametrize(
    ("bookmarks", "title"),
    ((["Mort"], "Mort"), (["Chapter 1", "Chapter 2"], ""), ([], "")),
)
def test_a_pdf_without_a_title_tag_takes_its_only_top_bookmark(
    tmp_path, *, bookmarks, title
):
    path = write_pdf(tmp_path / "mort.pdf", Creator="Word", bookmarks=bookmarks)

    assert DiskBookFiles().read(path) == NOTHING | {"title": title}


def test_a_pdf_without_tags_gives_nothing(tmp_path):
    path = write_pdf(tmp_path / "mort.pdf")

    assert DiskBookFiles().read(path) == NOTHING


def test_exists_is_true_for_a_file_only(tmp_path):
    path = write_epub(tmp_path / "mort.epub")

    assert DiskBookFiles().exists(path)
    assert not DiskBookFiles().exists(tmp_path)
    assert not DiskBookFiles().exists(tmp_path / "missing.epub")


def test_the_pages_of_an_epub_are_its_text_in_reading_order(tmp_path):
    path = write_epub_pages(
        tmp_path / "dune.epub",
        [
            "<h1>DUNE</h1>\n<p>Frank&nbsp;Herbert</p>",
            "<style>p { color: red }</style><script>let a;</script><p>ISBN 1</p>",
            "   ",
        ],
    )

    assert DiskBookFiles().pages(path) == "DUNE Frank Herbert\n\nISBN 1"


def test_the_pages_of_an_epub_are_found_beside_a_package_at_the_top(tmp_path):
    path = write_epub_pages(tmp_path / "dune.EPUB", ["<p>Dune</p>"], package="b.opf")

    assert DiskBookFiles().pages(path) == "Dune"


def test_the_pages_are_the_first_five_and_the_last_two_each_cut_short(tmp_path):
    bodies = [f"page {number} " + "x" * 3000 for number in range(9)]
    epub = write_epub_pages(tmp_path / "long.epub", bodies)
    pdf = write_text_pdf(tmp_path / "long.pdf", [f"page {n}" for n in range(9)])

    pages = DiskBookFiles().pages(epub).split("\n\n")

    assert [page[:6] for page in pages] == [
        f"page {number}" for number in (0, 1, 2, 3, 4, 7, 8)
    ]
    assert {len(page) for page in pages} == {2000}
    assert DiskBookFiles().pages(pdf) == "\n\n".join(
        f"page {number}" for number in (0, 1, 2, 3, 4, 7, 8)
    )


def test_the_pages_of_a_pdf_are_the_text_it_holds(tmp_path):
    path = write_text_pdf(tmp_path / "dune.pdf", ["DUNE", "Frank  Herbert"])

    assert DiskBookFiles().pages(path) == "DUNE\n\nFrank Herbert"


def test_a_file_that_gives_no_text_has_no_pages(tmp_path):
    images = write_pdf(tmp_path / "images.pdf")
    no_package = write_epub(tmp_path / "bare.epub", package=None)
    torn = write_epub_pages(tmp_path / "torn.epub", ["<p>Dune</p>"], missing=[0])
    damaged = damage_epub(write_deflated_epub(tmp_path / "damaged.epub"))
    not_a_pdf = tmp_path / "broken.pdf"
    not_a_pdf.write_bytes(b"not a PDF")
    text = tmp_path / "notes.txt"
    text.write_text("Dune")

    for path in (images, no_package, torn, damaged, not_a_pdf, text):
        assert not DiskBookFiles().pages(path), path
    assert not DiskBookFiles().pages(tmp_path / "gone.pdf")
