from pathlib import Path
from unittest.mock import MagicMock, call

import pytest

from erudite.mills import ClassificationService
from erudite.pacts import (
    BOOK_FIELDS,
    BookFieldsData,
    ChangeDTO,
    ClassifyOutcome,
    DecisionDTO,
    NotFoundError,
    ProposalOutcome,
    SyncType,
)

BOOK = 7
NO_AUTHOR = {
    "title": "scan_0042",
    "authors": [],
    "isbn10": "",
    "isbn13": "",
    "series": "",
    "series_position": "",
}


SCAN = Path("/books/scan_0042.pdf")
PAGES = "DUNE Frank Herbert ISBN 978-0-441-17271-9"


def _service(*, held=None, waiting=False):
    books, decisions = MagicMock(), MagicMock()
    decisions.exists.return_value = waiting
    books.fields.return_value = NO_AUTHOR | (held or {})
    service = ClassificationService(
        books=books,
        raw_books=books.raw_books,
        decisions=decisions,
        syncs=books.syncs,
        disk=books.disk,
        model=books.model,
        transaction=MagicMock(),
    )
    return service, books, decisions


def _reading(*, pages=PAGES, details=None, **kwargs):
    """Return a service for a book with one file that gives `pages`."""
    service, books, decisions = _service(**kwargs)
    books.raw_books.files.return_value = [SCAN]
    books.disk.pages.return_value = pages
    books.model.details.return_value = details or {
        "title": "Dune",
        "authors": ["Frank Herbert"],
    }
    return service, books, decisions


def test_the_book_field_names_are_the_keys_of_the_book_fields():
    assert set(BOOK_FIELDS) == BookFieldsData.__optional_keys__


def test_a_proposal_for_fields_the_book_does_not_hold_is_filled_at_once():
    service, books, decisions = _service()
    proposal = {"authors": ["Frank Herbert"], "isbn13": "9780441172719"}

    outcome = service.propose(BOOK, proposal)

    assert outcome == ProposalOutcome.FILLED
    books.fill_empty.assert_called_once_with(BOOK, proposal)
    decisions.create.assert_not_called()


def test_a_proposal_for_a_field_the_book_holds_fills_nothing_and_waits():
    service, books, decisions = _service()
    books.fill_empty.return_value = False
    proposal = {"title": "Dune", "authors": ["Frank Herbert"]}

    outcome = service.propose(BOOK, proposal)

    assert outcome == ProposalOutcome.WAITING
    decisions.create.assert_called_once_with(BOOK, proposal)


def test_a_proposal_waits_when_the_book_got_one_of_its_fields_after_the_read():
    service, books, decisions = _service()
    books.fill_empty.return_value = False
    proposal = {"series": "Dune"}

    outcome = service.propose(BOOK, proposal)

    assert outcome == ProposalOutcome.WAITING
    decisions.create.assert_called_once_with(BOOK, proposal)


def test_a_proposal_is_skipped_when_a_decision_came_to_wait_after_the_check():
    service, books, decisions = _service()
    books.fill_empty.return_value = False
    decisions.create.return_value = False

    outcome = service.propose(BOOK, {"title": "Dune"})

    assert outcome == ProposalOutcome.ALREADY_WAITING


def test_a_book_with_a_waiting_decision_is_left_alone():
    service, books, decisions = _service(waiting=True)

    outcome = service.propose(BOOK, {"authors": ["Frank Herbert"]})

    assert outcome == ProposalOutcome.ALREADY_WAITING
    decisions.exists.assert_called_once_with(BOOK)
    books.fill_empty.assert_not_called()
    decisions.create.assert_not_called()


def test_a_proposal_that_says_what_the_book_says_brings_nothing_new():
    service, books, decisions = _service(held={"authors": ["Frank Herbert"]})

    outcome = service.propose(
        BOOK, {"title": "scan_0042", "authors": ["Frank Herbert"], "isbn10": ""}
    )

    assert outcome == ProposalOutcome.NOTHING_NEW
    books.fill_empty.assert_not_called()
    decisions.create.assert_not_called()


def test_only_the_values_that_differ_from_the_book_are_filled():
    service, books, _ = _service()

    outcome = service.propose(
        BOOK, {"title": "scan_0042", "authors": ["Frank Herbert"], "series": ""}
    )

    assert outcome == ProposalOutcome.FILLED
    books.fill_empty.assert_called_once_with(BOOK, {"authors": ["Frank Herbert"]})


def test_proposed_author_names_are_trimmed_once_each_and_never_empty():
    service, books, _ = _service()

    service.propose(BOOK, {"authors": [" Frank Herbert", "Frank Herbert ", "", " "]})

    books.fill_empty.assert_called_once_with(BOOK, {"authors": ["Frank Herbert"]})


def test_authors_the_book_holds_are_nothing_new_however_they_are_written():
    service, books, decisions = _service(held={"authors": ["Frank Herbert"]})

    outcome = service.propose(BOOK, {"authors": ["Frank Herbert", " Frank Herbert"]})

    assert outcome == ProposalOutcome.NOTHING_NEW
    books.fill_empty.assert_not_called()
    decisions.create.assert_not_called()


def test_what_the_model_reads_waits_as_a_decision_with_the_isbn_of_the_text():
    service, books, decisions = _reading()

    outcome = service.classify(BOOK)

    assert outcome == ClassifyOutcome.WAITING
    books.disk.pages.assert_called_once_with(SCAN)
    books.model.details.assert_called_once_with(PAGES)
    decisions.create.assert_called_once_with(
        BOOK, {"title": "Dune", "authors": ["Frank Herbert"], "isbn13": "9780441172719"}
    )
    books.syncs.record.assert_called_once_with([BOOK], SyncType.CLASSIFICATION)
    books.fill.assert_not_called()
    books.fill_empty.assert_not_called()


def test_a_classification_waits_also_where_the_book_holds_none_of_the_fields():
    service, books, decisions = _reading(
        pages="A book.", details={"title": "scan_0042", "authors": ["Frank Herbert"]}
    )

    outcome = service.classify(BOOK)

    assert outcome == ClassifyOutcome.WAITING
    decisions.create.assert_called_once_with(BOOK, {"authors": ["Frank Herbert"]})
    books.fill_empty.assert_not_called()


def test_a_classification_reads_the_first_file_that_gives_text():
    service, books, _decisions = _reading()
    images, other = Path("/books/images.pdf"), Path("/books/other.epub")
    books.raw_books.files.return_value = [images, SCAN, other]
    books.disk.pages.side_effect = ["", PAGES, "Another text."]

    assert service.classify(BOOK) == ClassifyOutcome.WAITING

    assert books.disk.pages.call_args_list == [call(images), call(SCAN)]
    books.model.details.assert_called_once_with(PAGES)


def test_a_book_whose_files_give_no_text_gets_no_proposal_and_a_log_entry():
    service, books, decisions = _reading(pages="")

    outcome = service.classify(BOOK)

    assert outcome == ClassifyOutcome.NO_TEXT
    books.model.details.assert_not_called()
    decisions.create.assert_not_called()
    books.syncs.record.assert_called_once_with([BOOK], SyncType.CLASSIFICATION)


def test_a_book_without_a_file_is_not_classified():
    service, books, decisions = _service()
    books.raw_books.files.return_value = []

    outcome = service.classify(BOOK)

    assert outcome == ClassifyOutcome.NO_FILE
    books.disk.pages.assert_not_called()
    decisions.create.assert_not_called()
    books.syncs.record.assert_not_called()


def test_a_classification_does_not_ask_the_model_while_a_decision_waits():
    service, books, decisions = _reading(waiting=True)

    outcome = service.classify(BOOK)

    assert outcome == ClassifyOutcome.ALREADY_WAITING
    books.model.details.assert_not_called()
    decisions.create.assert_not_called()
    books.syncs.record.assert_not_called()


def test_a_classification_that_reads_what_the_book_holds_brings_nothing_new():
    service, books, decisions = _reading(
        pages="A book.",
        details={"title": "Dune", "authors": [" Frank Herbert "]},
        held={"title": "Dune", "authors": ["Frank Herbert"]},
    )

    outcome = service.classify(BOOK)

    assert outcome == ClassifyOutcome.NOTHING_NEW
    decisions.create.assert_not_called()
    books.syncs.record.assert_called_once_with([BOOK], SyncType.CLASSIFICATION)


def test_a_classification_gives_way_to_a_decision_that_came_after_its_check():
    service, _books, decisions = _reading()
    decisions.create.return_value = False

    assert service.classify(BOOK) == ClassifyOutcome.ALREADY_WAITING


@pytest.mark.parametrize(
    ("pages", "isbns"),
    (
        ("ISBN 0-441-17271-7", {"isbn10": "0441172717"}),
        ("isbn-10: 080442957x", {"isbn10": "080442957X"}),
        ("ISBN-13: 978\u20100\u2010441\u201017271\u20109", {"isbn13": "9780441172719"}),
        (
            "ISBN 9780441172719 (pbk) ISBN 0441172717 ISBN 9780552131063",
            {"isbn13": "9780441172719", "isbn10": "0441172717"},
        ),
        # A wrong check digit, another prefix, no ISBN before the number.
        ("ISBN 978-0-441-17271-8", {}),
        ("ISBN 0-441-17271-8", {}),
        ("ISBN 9770441172712", {}),
        ("ISBN 978044117271X", {}),
        ("Printed 9780441172719", {}),
    ),
)
def test_an_isbn_is_proposed_from_the_text_when_its_check_digit_is_right(pages, isbns):
    service, _books, decisions = _reading(pages=pages)

    service.classify(BOOK)

    decisions.create.assert_called_once_with(
        BOOK, {"title": "Dune", "authors": ["Frank Herbert"]} | isbns
    )


def test_the_model_is_not_believed_about_an_isbn():
    service, _books, decisions = _reading(
        pages="A book.", details={"title": "Dune", "authors": []}
    )

    service.classify(BOOK)

    decisions.create.assert_called_once_with(BOOK, {"title": "Dune"})


def test_a_decision_shows_each_proposed_field_beside_what_the_book_holds():
    service, _books, decisions = _service(held={"isbn13": "9780441172719"})
    decisions.get.return_value = {
        "isbn13": "9780441013593",
        "authors": ["Frank Herbert"],
        "title": "Dune",
    }

    decision = service.decision(BOOK)

    assert decision == DecisionDTO(
        book_id=BOOK,
        title="scan_0042",
        authors=(),
        changes=(
            ChangeDTO(name="title", held="scan_0042", proposed="Dune"),
            ChangeDTO(name="authors", held=(), proposed=("Frank Herbert",)),
            ChangeDTO(name="isbn13", held="9780441172719", proposed="9780441013593"),
        ),
    )
    decisions.get.assert_called_once_with(BOOK)


def test_a_book_without_a_waiting_decision_shows_no_change():
    service, _books, decisions = _service(held={"authors": ["Frank Herbert"]})
    decisions.get.return_value = None

    assert service.decision(BOOK) == DecisionDTO(
        book_id=BOOK, title="scan_0042", authors=("Frank Herbert",), changes=()
    )


def test_deciding_writes_the_accepted_fields_and_removes_the_decision():
    service, books, decisions = _service()
    decisions.get.return_value = {"title": "Dune", "authors": ["Frank Herbert"]}

    service.decide(BOOK, ["authors", "isbn13"])

    books.fill.assert_called_once_with(BOOK, {"authors": ["Frank Herbert"]})
    decisions.delete.assert_called_once_with(BOOK)


def test_deciding_for_a_book_without_a_waiting_decision_is_not_found():
    service, books, decisions = _service()
    decisions.get.return_value = None

    with pytest.raises(NotFoundError, match="No decision waits for book 7"):
        service.decide(BOOK, ["title"])

    books.fill.assert_not_called()
    decisions.delete.assert_not_called()
