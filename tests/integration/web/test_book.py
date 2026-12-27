import datetime as dt
from http import HTTPStatus

import pytest
from django.core.files.base import ContentFile

from erudite.links.db.django.models import Author, Book
from erudite.pacts import (
    BookDTO,
    BookSource,
    BookSummaryDTO,
    RawBookDTO,
    ReadingDTO,
    ReadingStatus,
)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media")]

TEMPLATES = [
    "erudite/pages/book.html",
    "erudite/base.html",
    "erudite/parts/raw_books.html",
]


def test_the_book_page_shows_everything_the_book_holds(browser):
    book = Book.objects.create(
        title="Fantastic Mr Fox",
        series="Dahl",
        series_position="2",
        description="A fox outwits\nthree farmers.",
        open_library_work="OL45804W",
        rating=4,
        date_added=dt.date(2019, 12, 24),
        date_read=dt.date(2020, 3, 1),
    )
    book.raw_books.create(
        source=BookSource.GOODREADS,
        key="386372",
        title="Fantastic Mr. Fox",
        authors=["Roald Dahl"],
        isbn10="0140328726",
        isbn13="9780140328721",
        series="Dahl",
        series_position="2",
        rating=5,
        date_added=dt.date(2019, 12, 25),
        date_read=dt.date(2020, 3, 2),
        status=ReadingStatus.READ,
    )
    book.raw_books.create(
        source=BookSource.FILE, key="c0ffee", title="fox", path="/books/fox.epub"
    )
    book.credits.create(author=Author.objects.create(name="Roald Dahl"))
    book.cover.save("fox.jpg", ContentFile(b"a JPEG"))

    response = browser.get(f"/books/{book.pk}/")

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == TEMPLATES
    assert response.context["book"] == BookDTO(
        summary=BookSummaryDTO(
            book_id=book.pk,
            title="Fantastic Mr Fox",
            authors=("Roald Dahl",),
            series="Dahl",
            series_position="2",
            status="To read",
        ),
        description="A fox outwits\nthree farmers.",
        cover_url="/media/covers/fox.jpg",
        open_library_work="OL45804W",
        reading=ReadingDTO(
            rating=4, date_added=dt.date(2019, 12, 24), date_read=dt.date(2020, 3, 1)
        ),
        raw_books=(
            RawBookDTO(
                source="File",
                key="c0ffee",
                path="/books/fox.epub",
                title="fox",
                authors=(),
                isbn10="",
                isbn13="",
                series="",
                series_position="",
                status="",
                reading=ReadingDTO(rating=None, date_added=None, date_read=None),
            ),
            RawBookDTO(
                source="Goodreads",
                key="386372",
                path="",
                title="Fantastic Mr. Fox",
                authors=("Roald Dahl",),
                isbn10="0140328726",
                isbn13="9780140328721",
                series="Dahl",
                series_position="2",
                status="Read",
                reading=ReadingDTO(
                    rating=5,
                    date_added=dt.date(2019, 12, 25),
                    date_read=dt.date(2020, 3, 2),
                ),
            ),
        ),
    )
    assert "<strong>Goodreads</strong>" in response.text
    for shown in (
        "Fantastic Mr. Fox",
        "0140328726",
        "9780140328721",
        "Read",
        "2019-12-25",
        "2020-03-02",
        "386372",
        "/books/fox.epub",
    ):
        assert shown in response.text
    # The content hash of a file is not shown; the path identifies the file.
    assert "c0ffee" not in response.text
    assert "<h1>Fantastic Mr Fox</h1>" in response.text
    assert "Roald Dahl" in response.text
    assert "#2" in response.text
    assert 'src="/media/covers/fox.jpg"' in response.text
    assert "<p>A fox outwits<br>three farmers.</p>" in response.text
    assert (
        '<a href="https://openlibrary.org/works/OL45804W">OL45804W</a>'
    ) in response.text
    assert f'<a href="/books/{book.pk}/open-library/">Find on Open Library</a>' in (
        response.text
    )
    assert f'<a href="/books/{book.pk}/classify/">Classify from the file</a>' in (
        response.text
    )
    assert f'href="/admin/erudite_db/book/{book.pk}/change/"' in response.text
    assert '<a href="/">Back to the library</a>' in response.text


def test_the_book_page_says_what_a_bare_book_lacks(browser):
    book = Book.objects.create(title="scan_0042")

    response = browser.get(f"/books/{book.pk}/")

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == TEMPLATES
    assert response.context["book"] == BookDTO(
        summary=BookSummaryDTO(
            book_id=book.pk,
            title="scan_0042",
            authors=(),
            series="",
            series_position="",
            status="To read",
        ),
        description="",
        cover_url="",
        open_library_work="",
        reading=ReadingDTO(rating=None, date_added=None, date_read=None),
        raw_books=(),
    )
    assert "No cover" in response.text
    assert "No description." in response.text
    assert "No work picked." in response.text
    assert "No file and no Goodreads entry." in response.text
    assert "<img" not in response.text


def test_the_book_page_does_not_know_a_book_the_library_lacks(browser):
    response = browser.get("/books/404/")

    assert response.status_code == HTTPStatus.NOT_FOUND
