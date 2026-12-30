from http import HTTPStatus
from urllib.error import URLError

import pytest
from django.contrib.messages import get_messages
from django.test import Client

from erudite.links.db.django.models import Author, Book, Decision, Sync
from erudite.pacts import FoundWorksDTO, PickerDTO
from tests.open_library import BARE, BARE_WORK, COVER, FOX, FOX_ID, FOX_WORK

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("media")]

TEMPLATES = ["erudite/pages/open_library.html", "erudite/base.html"]
WORKS = "erudite/parts/works.html"
WORKS_URL = "/books/open-library/works/"


@pytest.fixture(name="book")
def book_fixture():
    book = Book.objects.create(title="mr fox 2", isbn13="9780140328721")
    book.credits.create(author=Author.objects.create(name="Dahl"))
    return book


def _url(book, query=""):
    return f"/books/{book.pk}/open-library/{query}"


def _messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_the_picker_shows_at_once_and_asks_for_the_works_itself(
    browser, book, *, open_library
):
    response = browser.get(_url(book))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == TEMPLATES
    assert response.context["picker"] == PickerDTO(
        book_id=book.pk,
        title="mr fox 2",
        authors=("Dahl",),
        query="mr fox 2 Dahl",
        searches=("isbn:9780140328721", "mr fox 2 Dahl"),
    )
    assert response.context["works"] == (
        f"{WORKS_URL}?search=isbn%3A9780140328721&search=mr+fox+2+Dahl"
    )
    assert not open_library.requests
    assert not response.context["queue"]
    assert response.context["after"] == f"/books/{book.pk}/"
    assert "“mr fox 2” by Dahl" in response.text
    assert 'value="mr fox 2 Dahl"' in response.text
    assert (
        f'hx-get="{WORKS_URL}?search=isbn%3A9780140328721&amp;search=mr+fox+2+Dahl"'
    ) in response.text
    assert 'hx-trigger="load"' in response.text
    assert "Searching Open Library…" in response.text
    assert "vendor/htmx.min.js" in response.text
    assert 'name="queue"' not in response.text
    assert f'<a href="/books/{book.pk}/">Back to the book</a>' in response.text
    assert "Skip this book" not in response.text


def test_the_picker_keeps_the_typed_search_and_the_queue(
    browser, book, *, open_library
):
    response = browser.get(_url(book), {"q": "fantastic fox", "queue": ["5", "6"]})

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == TEMPLATES
    assert not open_library.requests
    assert response.context["picker"].query == "fantastic fox"
    assert response.context["picker"].searches == ("fantastic fox",)
    assert response.context["works"] == f"{WORKS_URL}?search=fantastic+fox"
    assert response.context["queue"] == [5, 6]
    assert response.context["after"] == "/books/5/open-library/?queue=6"
    assert 'value="fantastic fox"' in response.text
    assert f'hx-get="{WORKS_URL}?search=fantastic+fox"' in response.text
    assert (
        '<input type="hidden" name="queue" value="5">'
        '<input type="hidden" name="queue" value="6">'
    ) in response.text
    assert '<a href="/books/5/open-library/?queue=6">Skip this book</a>' in (
        response.text
    )


def test_the_works_are_the_ones_the_first_visit_asks_for(
    browser, book, *, open_library
):
    open_library.searches = {"isbn:9780140328721": [FOX], "mr fox 2 Dahl": [BARE, FOX]}

    response = browser.get(browser.get(_url(book)).context["works"])

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == [WORKS]
    assert open_library.queries == ["isbn:9780140328721", "mr fox 2 Dahl"]
    assert response.context["found"] == FoundWorksDTO(works=(FOX_WORK, BARE_WORK))
    assert "<html" not in response.text
    assert "https://covers.openlibrary.org/b/id/6498519-M.jpg" in response.text
    assert "First published in 1970." in response.text
    assert "161 editions." in response.text
    assert "No cover" in response.text
    assert "1 edition." in response.text
    assert "<p>A fox outwits<br>three farmers.</p>" in response.text
    assert "No description." in response.text
    assert '<a href="https://openlibrary.org/works/OL45804W">' in response.text
    assert "OL45804W at Open Library" in response.text
    assert 'form="pick-work"' in response.text
    assert f'value="{FOX_ID}"' in response.text
    assert "<form" not in response.text
    assert "Search again" not in response.text


def test_the_works_are_the_ones_found_for_what_the_user_typed(browser, open_library):
    response = browser.get(WORKS_URL, {"search": "fantastic fox"})

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == [WORKS]
    assert open_library.queries == ["fantastic fox"]
    assert response.context["found"] == FoundWorksDTO(works=())
    assert "Open Library found no work." in response.text


def test_the_works_of_no_search_ask_open_library_nothing(browser, open_library):
    response = browser.get(WORKS_URL, {"search": " "})

    assert response.status_code == HTTPStatus.OK
    assert response.context["found"] == FoundWorksDTO(works=())
    assert not open_library.requests
    assert "Open Library found no work." in response.text


def test_the_works_say_when_open_library_gives_no_answer(browser, open_library):
    open_library.error = URLError("timed out")

    response = browser.get(WORKS_URL, {"search": "mr fox 2 Dahl"})

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == [WORKS]
    assert response.context["found"] == FoundWorksDTO(
        works=(), failure="Open Library gave no answer: <urlopen error timed out>"
    )
    assert not _messages(response)
    assert "Open Library gave no answer" in response.text
    assert f'hx-get="{WORKS_URL}?search=mr+fox+2+Dahl"' in response.text
    assert "Search again" in response.text
    assert "Open Library found no work." not in response.text


def test_the_works_take_no_pick(browser, open_library):
    response = browser.post(WORKS_URL, {"work": FOX_ID})

    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert not open_library.requests


@pytest.mark.parametrize("method", ("get", "post"))
def test_the_picker_does_not_know_a_book_the_library_lacks(
    browser, open_library, *, method
):
    response = getattr(browser, method)("/books/404/open-library/", {"work": FOX_ID})

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert not open_library.requests


def test_a_pick_writes_the_work_to_the_book(browser, book, *, open_library):
    open_library.searches = {f"key:/works/{FOX_ID}": [FOX]}

    response = browser.post(_url(book), {"work": FOX_ID})

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == f"/books/{book.pk}/"
    assert _messages(response) == ["The picked work is written to the book."]
    book.refresh_from_db()
    assert book.title == "Fantastic Mr Fox"
    assert [str(credit) for credit in book.credits.all()] == ["Roald Dahl"]
    assert book.description == "A fox outwits\nthree farmers."
    assert book.open_library_work == FOX_ID
    assert book.cover.name == f"covers/{book.pk}.jpg"
    assert book.cover.read() == COVER
    assert book.isbn13 == "9780140328721"
    assert [(sync.book, sync.sync_type) for sync in Sync.objects.all()] == [
        (book, "open_library")
    ]


def test_a_pick_without_the_csrf_token_changes_nothing(book, *, open_library):
    # The default test client skips the CSRF check.
    stranger = Client(enforce_csrf_checks=True)
    open_library.searches = {f"key:/works/{FOX_ID}": [FOX]}

    response = stranger.post(_url(book), {"work": FOX_ID})

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert not open_library.requests
    book.refresh_from_db()
    assert book.title == "mr fox 2"


def test_a_pick_leaves_a_waiting_decision_only_what_it_did_not_write(
    browser, book, *, open_library
):
    open_library.searches = {f"key:/works/{FOX_ID}": [FOX]}
    proposed = {"title": "mr_fox_final", "authors": ["R. D."], "series": "Fox"}
    Decision.objects.create(book=book, proposed=proposed)

    browser.post(_url(book), {"work": FOX_ID})

    assert Decision.objects.get().proposed == {"series": "Fox"}


@pytest.mark.parametrize(
    ("queue", "target"),
    (
        ("queue=5&queue=6", "/books/5/open-library/?queue=6"),
        ("queue=5", "/books/5/open-library/"),
        ("", None),
    ),
)
def test_a_pick_leads_to_the_next_book_of_the_queue(
    browser, book, *, open_library, queue, target
):
    open_library.searches = {f"key:/works/{FOX_ID}": [FOX]}

    response = browser.post(_url(book, f"?{queue}"), {"work": FOX_ID})

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == (target or f"/books/{book.pk}/")


@pytest.mark.parametrize("method", ("get", "post"))
@pytest.mark.parametrize("queue", ("queue=x", "queue=5&queue=x", "queue=-5"))
def test_a_queue_that_names_no_books_is_not_found(
    browser, book, *, open_library, method, queue
):
    # Data sent with a GET replaces the query of the address.
    data = {"work": FOX_ID} if method == "post" else None

    response = getattr(browser, method)(_url(book, f"?{queue}"), data)

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert not open_library.requests


@pytest.mark.usefixtures("open_library")
def test_a_pick_of_a_work_open_library_lacks_is_not_found(browser, book):
    response = browser.post(_url(book), {"work": FOX_ID})

    assert response.status_code == HTTPStatus.NOT_FOUND
    book.refresh_from_db()
    assert book.title == "mr fox 2"


@pytest.mark.parametrize("work", ("", "45804", "OL45804W/../x"))
def test_a_pick_of_something_that_is_no_work_id_is_not_found(
    browser, book, *, open_library, work
):
    response = browser.post(_url(book), {"work": work})

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert not open_library.requests


def test_a_pick_that_open_library_does_not_answer_changes_nothing(
    browser, book, *, open_library
):
    open_library.error = URLError("timed out")

    response = browser.post(_url(book, "?queue=5"), {"work": FOX_ID})

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == _url(book, "?queue=5")
    assert _messages(response) == [
        "Open Library gave no answer: <urlopen error timed out>"
    ]
    book.refresh_from_db()
    assert book.title == "mr fox 2"
    assert not book.cover


@pytest.mark.usefixtures("open_library")
def test_the_picker_shows_a_book_that_names_no_author(browser):
    book = Book.objects.create(title="scan_0042")

    response = browser.get(_url(book))

    assert response.status_code == HTTPStatus.OK
    assert response.context["picker"].authors == ()
    assert "“scan_0042”, with no author." in response.text


@pytest.mark.parametrize(
    ("books", "target"),
    (
        (["7", "5", "6"], "/books/7/open-library/?queue=5&queue=6"),
        (["7"], "/books/7/open-library/"),
    ),
)
def test_the_selected_books_go_to_the_picker_as_a_queue(browser, *, books, target):
    response = browser.get("/books/open-library/", {"book": books})

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == target


@pytest.mark.parametrize("books", ([], ["x"], ["7", ""]))
def test_a_selection_that_names_no_books_goes_back_to_the_list(browser, *, books):
    response = browser.get("/books/open-library/", {"book": books})

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == "/"
    assert _messages(response) == ["Select the books to find on Open Library."]
