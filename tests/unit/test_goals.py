from unittest.mock import MagicMock

import pytest

from erudite.mills import GoalService
from erudite.pacts import (
    BookSummaryDTO,
    GoalDTO,
    LibraryBookDTO,
    NotFoundError,
    StepDTO,
)
from tests.transactions import inside_transaction

GOAL = 3
TEXT = "Become a software architect"


def _step(book_id):
    book = BookSummaryDTO(
        book_id=book_id,
        title=f"Book {book_id}",
        authors=(),
        series="",
        series_position="",
        status="To read",
    )
    return StepDTO(book=book, reason="")


def _library(*book_ids):
    return [
        LibraryBookDTO(book_id=book_id, title="", authors=(), description="")
        for book_id in book_ids
    ]


def _service(*, path=(), library=range(1, 10), dropped=(), proposed=()):
    """Return a service for a goal with `path`; the model names `proposed`."""
    goals, books, model = MagicMock(), MagicMock(), MagicMock()
    goals.get.return_value = GoalDTO(
        goal_id=GOAL, text=TEXT, steps=tuple(_step(book_id) for book_id in path)
    )
    goals.dropped.return_value = set(dropped)
    books.catalog.return_value = _library(*library)
    model.path.return_value = [
        {"book_id": book_id, "reason": f" why {book_id} "} for book_id in proposed
    ]
    service = GoalService(
        goals=goals, books=books, model=model, transaction=goals.transaction
    )
    return service, goals, model


def test_a_run_puts_the_books_the_model_names_on_an_empty_path_in_its_order():
    service, goals, model = _service(proposed=[5, 2, 7])

    assert service.build(GOAL) == 3

    model.path.assert_called_once_with(TEXT, _library(*range(1, 10)))
    goals.arrange.assert_called_once_with(
        GOAL, [5, 2, 7], reasons={5: "why 5", 2: "why 2", 7: "why 7"}
    )


def test_a_run_keeps_the_order_of_the_path_and_puts_a_new_book_after_its_neighbour():
    service, goals, _ = _service(path=[1, 2, 3], proposed=[9, 2, 8, 7, 1])

    assert service.build(GOAL) == 3

    goals.arrange.assert_called_once_with(
        GOAL, [9, 1, 2, 8, 7, 3], reasons={9: "why 9", 8: "why 8", 7: "why 7"}
    )


def test_a_run_leaves_out_an_invented_book_a_dropped_one_and_a_second_naming():
    service, goals, _ = _service(path=[1], dropped=[4], proposed=[404, 4, 6, 6, 1])

    assert service.build(GOAL) == 1

    goals.dropped.assert_called_once_with(GOAL)
    goals.arrange.assert_called_once_with(GOAL, [6, 1], reasons={6: "why 6"})


def test_a_run_on_an_empty_library_does_not_ask_the_model():
    service, goals, model = _service(library=())

    assert service.build(GOAL) == 0

    model.path.assert_not_called()
    goals.arrange.assert_not_called()


def test_a_run_reads_the_path_again_after_the_model_answers():
    service, goals, model = _service(path=[1, 2], proposed=[1, 2, 3])
    answer = model.path.return_value

    def change_the_path(*_):
        goals.get.return_value = GoalDTO(goal_id=GOAL, text=TEXT, steps=(_step(1),))
        goals.dropped.return_value = {2}
        return answer

    model.path.side_effect = change_the_path

    assert service.build(GOAL) == 1

    goals.arrange.assert_called_once_with(GOAL, [1, 3], reasons={3: "why 3"})


def test_a_run_reads_and_writes_the_path_in_one_transaction():
    service, goals, _ = _service(proposed=[1])

    service.build(GOAL)

    assert inside_transaction(goals) == ["get", "dropped", "arrange"]


def test_a_new_goal_is_stored_as_given():
    service, goals, _ = _service()

    assert service.create(TEXT) is goals.create.return_value

    goals.create.assert_called_once_with(TEXT)


def test_an_added_book_goes_to_the_end_of_the_path():
    service, goals, _ = _service(path=[1, 2])

    service.add(GOAL, 5)

    goals.arrange.assert_called_once_with(GOAL, [1, 2, 5], reasons={})


def test_adding_a_book_that_is_on_the_path_changes_nothing():
    service, goals, _ = _service(path=[1, 2])

    service.add(GOAL, 1)

    goals.arrange.assert_not_called()


@pytest.mark.parametrize(
    ("position", "order"),
    ((0, [3, 1, 2, 4]), (1, [1, 3, 2, 4]), (3, [1, 2, 4, 3]), (99, [1, 2, 4, 3])),
)
def test_a_moved_book_takes_the_position_and_one_past_the_end_is_the_end(
    position, order
):
    service, goals, _ = _service(path=[1, 2, 3, 4])

    service.move(GOAL, 3, position=position)

    goals.arrange.assert_called_once_with(GOAL, order, reasons={})


def test_a_book_that_is_not_on_the_path_cannot_be_moved():
    service, goals, _ = _service(path=[1, 2])

    with pytest.raises(NotFoundError, match="Book 5 is not on the path of goal 3"):
        service.move(GOAL, 5, position=0)

    goals.arrange.assert_not_called()
