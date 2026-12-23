from http import HTTPStatus
from urllib.error import URLError

import pytest
from django.contrib.messages import get_messages
from django.test import Client

from erudite.gates.web.django.classify import Row
from erudite.links.db.django.models import Author, Book, Decision, RawBook, Sync
from erudite.pacts import ChangeDTO, DecisionDTO
from tests.book_files import write_pdf, write_text_pdf

pytestmark = pytest.mark.django_db

TEMPLATES = [
    "erudite/pages/classify.html",
    "erudite/base.html",
    "erudite/parts/decision.html",
]
READING = ["erudite/pages/classify.html", "erudite/base.html"]
DECISION = "erudite/parts/decision.html"
PROPOSED = {"title": "Dune", "authors": ["Frank Herbert"], "isbn13": "9780441172719"}
ROWS = [
    Row(name="title", label="Title", held="scan_0042", proposed="Dune"),
    Row(name="authors", label="Authors", held="—", proposed="Frank Herbert"),
    Row(name="isbn13", label="ISBN-13", held="—", proposed="9780441172719"),
]


@pytest.fixture(name="book")
def book_fixture(tmp_path):
    """Return a book with one file, whose pages name the book and its ISBN."""
    path = write_text_pdf(
        tmp_path / "scan_0042.pdf", ["DUNE by Frank Herbert", "ISBN 978-0-441-17271-9"]
    )
    book = Book.objects.create(title="scan_0042")
    RawBook.objects.create(
        book=book, source="file", key="aa", title="scan_0042", path=str(path)
    )
    return book


def _url(book, query=""):
    return f"/books/{book.pk}/classify/{query}"


def _read(book):
    return f"/books/{book.pk}/classify/read/"


def _messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def _decision(book, *changes, authors=()):
    return DecisionDTO(
        book_id=book.pk, title=book.title, authors=authors, changes=changes
    )


def test_the_page_shows_at_once_and_posts_for_the_decision_itself(
    browser, book, *, local_model
):
    response = browser.get(_url(book))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == READING
    assert response.context["decision"] == _decision(book)
    assert response.context["rows"] == []
    assert not response.context["queue"]
    assert response.context["after"] == f"/books/{book.pk}/"
    assert not local_model.requests
    assert not Decision.objects.exists()
    assert "“scan_0042”, with no author." in response.text
    assert f'hx-post="/books/{book.pk}/classify/read/"' in response.text
    assert 'hx-trigger="load"' in response.text
    assert "X-CSRFToken" in response.text
    assert "The local model reads the file…" in response.text
    assert f'<a href="/books/{book.pk}/">Back to the book</a>' in response.text
    assert "Skip this book" not in response.text


def test_the_page_keeps_the_queue_and_offers_a_skip(browser, book, *, local_model):
    book.credits.create(author=Author.objects.create(name="Herbert"))

    response = browser.get(_url(book), {"queue": ["5", "6"]})

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == READING
    assert response.context["decision"] == _decision(book, authors=("Herbert",))
    assert response.context["rows"] == []
    assert response.context["queue"] == [5, 6]
    assert response.context["after"] == "/books/5/classify/?queue=6"
    assert not local_model.requests
    assert "“scan_0042” by Herbert." in response.text
    assert f'hx-post="/books/{book.pk}/classify/read/"' in response.text
    assert '<a href="/books/5/classify/?queue=6">Skip this book</a>' in response.text


def test_the_page_shows_a_waiting_decision_without_asking_the_model(
    browser, book, *, local_model
):
    Decision.objects.create(book=book, proposed=PROPOSED)

    response = browser.get(_url(book))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == TEMPLATES
    assert response.context["decision"] == _decision(
        book,
        ChangeDTO(name="title", held="scan_0042", proposed="Dune"),
        ChangeDTO(name="authors", held=(), proposed=("Frank Herbert",)),
        ChangeDTO(name="isbn13", held="", proposed="9780441172719"),
    )
    assert response.context["rows"] == ROWS
    assert not response.context["queue"]
    assert response.context["after"] == f"/books/{book.pk}/"
    assert not local_model.requests
    assert "hx-post" not in response.text
    assert "The local model reads the file…" not in response.text
    assert 'name="accept"' in response.text


def test_the_model_reads_the_file_and_its_proposal_waits_as_a_decision(
    browser, book, *, local_model
):
    response = browser.post(_read(book))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == [DECISION]
    assert response.context["decision"].book_id == book.pk
    assert response.context["rows"] == ROWS
    assert not response.context["note"]
    assert not response.context["failure"]
    (sent,) = local_model.sent
    assert sent["messages"][1]["content"] == (
        "DUNE by Frank Herbert\n\nISBN 978-0-441-17271-9"
    )
    assert Decision.objects.get().proposed == PROPOSED
    assert [sync.sync_type for sync in Sync.objects.all()] == ["classification"]
    book.refresh_from_db()
    assert book.title == "scan_0042"
    assert not book.credits.exists()
    assert "<html" not in response.text
    assert '<form method="post">' in response.text
    assert "csrfmiddlewaretoken" in response.text
    text = response.text
    for row in ROWS:
        assert f'name="accept"\n                     value="{row.name}"' in text
        assert f'<label for="accept-{row.name}">{row.label}</label>' in text
        assert f"<td>{row.held}</td>\n            <td>{row.proposed}</td>" in text
    assert "Accept the ticked fields" in response.text
    assert "Read the file again" not in response.text


@pytest.mark.parametrize(
    ("setup", "note", "logged"),
    (
        ("same", "The model read what the book holds already. Nothing changes.", 1),
        ("images", "No file of the book gives text to read; its pages may be", 1),
        ("no file", "The book has no file to read.", 0),
    ),
)
def test_a_run_that_leaves_no_decision_says_why(
    browser, book, *, tmp_path, local_model, setup, note, logged
):
    if setup == "same":
        local_model.details = {"title": "scan_0042", "authors": []}
        Book.objects.update(isbn13="9780441172719")
    elif setup == "images":
        RawBook.objects.update(path=str(write_pdf(tmp_path / "images.pdf")))
    else:
        RawBook.objects.all().delete()

    response = browser.post(_read(book))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == [DECISION]
    assert response.context["decision"] == _decision(book)
    assert response.context["rows"] == []
    assert response.context["note"].startswith(note)
    assert not response.context["failure"]
    assert not Decision.objects.exists()
    assert Sync.objects.count() == logged
    assert f'<p class="message">{note}' in response.text
    assert "<form" not in response.text


def test_a_run_says_when_the_model_gives_no_answer_and_offers_another(
    browser, book, *, local_model
):
    local_model.error = URLError("Connection refused")

    response = browser.post(_read(book))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == [DECISION]
    assert response.context["decision"] == _decision(book)
    assert response.context["rows"] == []
    assert not response.context["note"]
    assert response.context["failure"] == (
        "The model gemma3:4b at localhost:11434 gave no answer:"
        " <urlopen error Connection refused>"
    )
    assert not Decision.objects.exists()
    assert not Sync.objects.exists()
    assert "gave no answer" in response.text
    assert f'hx-post="/books/{book.pk}/classify/read/"' in response.text
    assert 'hx-target="#decision"' in response.text
    assert "Read the file again" in response.text


def test_accepting_writes_the_ticked_fields_and_drops_the_rest(browser, book):
    Decision.objects.create(book=book, proposed=PROPOSED)

    response = browser.post(_url(book), {"accept": ["authors", "isbn13", "series"]})

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == f"/books/{book.pk}/"
    assert _messages(response) == ["The accepted fields are written to the book."]
    book.refresh_from_db()
    assert book.title == "scan_0042"
    assert book.isbn13 == "9780441172719"
    assert [str(credit) for credit in book.credits.all()] == ["Frank Herbert"]
    assert not Decision.objects.exists()


def test_accepting_no_field_drops_the_decision_and_leads_to_the_next_book(
    browser, book
):
    Decision.objects.create(book=book, proposed=PROPOSED)

    response = browser.post(_url(book, "?queue=5&queue=6"))

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == "/books/5/classify/?queue=6"
    book.refresh_from_db()
    assert book.title == "scan_0042"
    assert not book.credits.exists()
    assert not Decision.objects.exists()


def test_the_page_asks_for_no_login_and_checks_the_csrf_token(book):
    Decision.objects.create(book=book, proposed=PROPOSED)
    strict = Client(enforce_csrf_checks=True)

    assert strict.get(_url(book)).status_code == HTTPStatus.OK
    assert strict.post(_url(book)).status_code == HTTPStatus.FORBIDDEN
    assert strict.post(_read(book)).status_code == HTTPStatus.FORBIDDEN
    assert Decision.objects.exists()


@pytest.mark.parametrize(
    ("method", "url"),
    (
        ("get", "/books/404/classify/"),
        ("post", "/books/404/classify/"),
        ("post", "/books/404/classify/read/"),
    ),
)
def test_the_page_does_not_know_a_book_the_library_lacks(browser, *, method, url):
    response = getattr(browser, method)(url)

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_deciding_without_a_waiting_decision_is_not_found(browser, book):
    assert browser.post(_url(book)).status_code == HTTPStatus.NOT_FOUND


def test_the_page_rejects_a_queue_item_that_is_no_book_number(browser, book):
    response = browser.get(_url(book, "?queue=x"))

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_the_page_takes_no_other_method(browser, book):
    assert browser.put(_url(book)).status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert browser.get(_read(book)).status_code == HTTPStatus.METHOD_NOT_ALLOWED


def test_the_selected_books_open_the_page_of_the_first_with_the_rest_queued(browser):
    response = browser.get("/books/classify/", {"book": ["3", "1", "2"]})

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == "/books/3/classify/?queue=1&queue=2"


@pytest.mark.parametrize("query", ("", "?book=x"))
def test_no_selected_book_leads_home_with_a_message(browser, query):
    response = browser.get(f"/books/classify/{query}")

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == "/"
    assert _messages(response) == ["Select the books to classify from their files."]
