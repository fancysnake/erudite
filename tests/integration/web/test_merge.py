from http import HTTPStatus

import pytest
from django.contrib.messages import get_messages
from django.core.files.base import ContentFile
from django.core.management import call_command

from erudite.links.db.django.models import Book, RawBook
from erudite.pacts import ReadingStatus
from tests.goodreads import MORT

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media")]

TEMPLATES = [
    "erudite/pages/merge.html",
    "erudite/base.html",
    "erudite/parts/raw_books.html",
    "erudite/parts/raw_books.html",
]
# The Polish edition of `MORT`: another Goodreads entry, not read.
MORT_PL = MORT | {
    "Book Id": "7576115",
    "Title": "Mort (Świat Dysku, #4)",
    "ISBN": '="8373375228"',
    "ISBN13": '=""',
    "My Rating": "0",
    "Date Read": "",
    "Exclusive Shelf": "to-read",
}


@pytest.fixture(name="export")
def export_fixture(goodreads_export):
    """Import both editions of Mort; return the path of the export."""
    path = str(goodreads_export(MORT, MORT_PL))
    call_command("import_goodreads", path)
    return path


def _books():
    return Book.objects.get(series="Discworld"), Book.objects.get(series="Świat Dysku")


def _url(*books):
    return "/books/merge/?" + "&".join(f"book={book.pk}" for book in books)


def _messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


@pytest.mark.usefixtures("export")
def test_the_merge_page_shows_each_selected_book_with_a_button_to_keep_it(browser):
    english, polish = _books()
    english.cover.save("mort.jpg", ContentFile(b"a JPEG"))
    library = browser.get("/").wsgi_request.services.library

    response = browser.get(_url(english, polish, english))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == TEMPLATES
    assert response.context["books"] == [
        library.book(english.pk),
        library.book(polish.pk),
    ]
    assert f'<a href="/books/{english.pk}/"><strong>Mort</strong></a>' in response.text
    assert 'src="/media/covers/mort.jpg"' in response.text
    assert "No cover" in response.text
    assert "2020-03-01" in response.text
    assert "2019-12-24" in response.text
    assert "9780552131063" in response.text
    assert "7576115" in response.text
    for book in (english, polish):
        assert f'<input type="hidden" name="keep" value="{book.pk}">' in response.text
    assert response.text.count("Keep this book") == len(TEMPLATES) // 2
    assert "A merge cannot be undone." in response.text


def test_a_merge_leaves_one_book_that_the_next_import_does_not_add_again(
    browser, export, *, capsys
):
    english, polish = _books()

    response = browser.post(_url(english, polish), {"keep": polish.pk})

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == f"/books/{polish.pk}/"
    assert _messages(response) == ["The selected books are now this book."]
    call_command("import_goodreads", export)
    assert capsys.readouterr().out == "Books added: 0. Already in the library: 2.\n"
    assert list(Book.objects.values_list("pk", "title", "status")) == [
        (polish.pk, "Mort", ReadingStatus.TO_READ)
    ]
    assert sorted(RawBook.objects.values_list("key", "book")) == [
        ("386372", polish.pk),
        ("7576115", polish.pk),
    ]
    page = browser.get(response.url)
    assert "386372" in page.text
    assert "7576115" in page.text


@pytest.mark.usefixtures("export")
@pytest.mark.parametrize("method", ("get", "post"))
@pytest.mark.parametrize("query", ("", "?book={0}", "?book={0}&book={0}", "?book=x"))
def test_a_merge_of_fewer_than_two_books_leads_back_to_the_library(
    browser, *, method, query
):
    english, _ = _books()

    response = getattr(browser, method)("/books/merge/" + query.format(english.pk))

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == "/"
    assert _messages(response) == ["Select two or more books to merge."]
    assert Book.objects.count() == len(_books())


@pytest.mark.usefixtures("export")
@pytest.mark.parametrize("method", ("get", "post"))
def test_a_merge_does_not_know_a_book_the_library_lacks(browser, method):
    english, _ = _books()

    url = f"/books/merge/?book={english.pk}&book=404"
    # The data of a GET would take the place of the query.
    data = {"keep": english.pk} if method == "post" else None

    response = getattr(browser, method)(url, data)

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert Book.objects.count() == len(_books())


@pytest.mark.usefixtures("export")
@pytest.mark.parametrize("keep", ("", "x", "404"))
def test_the_kept_book_is_one_of_the_selected_books(browser, keep):
    response = browser.post(_url(*_books()), {"keep": keep})

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert Book.objects.count() == len(_books())
