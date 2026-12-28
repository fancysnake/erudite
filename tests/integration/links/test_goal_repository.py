import pytest

from erudite.links.db.django.models import Author, Book, Goal, Step
from erudite.links.db.django.repositories import BookRepository, GoalRepository
from erudite.pacts import (
    BookSummaryDTO,
    GoalDTO,
    GoalSummaryDTO,
    LibraryBookDTO,
    NotFoundError,
    StepDTO,
)

pytestmark = pytest.mark.django_db

TEXT = "Become a software architect"


@pytest.fixture(name="goal")
def goal_fixture():
    return Goal.objects.create(text=TEXT)


@pytest.fixture(name="books")
def books_fixture():
    """Return three books; the first has two authors and a description."""
    books = [Book.objects.create(title=title) for title in ("Mort", "Dune", "Emma")]
    for position, name in enumerate(("Terry Pratchett", "Neil Gaiman")):
        author = Author.objects.create(name=name)
        books[0].credits.create(author=author, position=position)
    Book.objects.filter(pk=books[0].pk).update(description="Death takes an apprentice.")
    return books


def _summary(book, *authors):
    return BookSummaryDTO(
        book_id=book.pk,
        title=book.title,
        authors=authors,
        series="",
        series_position="",
        status="To read",
    )


def _steps(goal):
    return list(
        Step.objects.filter(goal=goal)
        .order_by("position", "book")
        .values_list("book", "position", "reason", "dropped")
    )


def test_a_new_goal_has_an_empty_path():
    goal_id = GoalRepository().create(TEXT)

    assert GoalRepository().get(goal_id) == GoalDTO(
        goal_id=goal_id, text=TEXT, steps=()
    )
    assert GoalRepository().summaries() == [
        GoalSummaryDTO(goal_id=goal_id, text=TEXT, books=0)
    ]


def test_a_goal_shows_the_books_on_its_path_in_order_without_the_dropped(goal, books):
    mort, dune, emma = books
    Step.objects.create(goal=goal, book=dune, position=0, reason="First.")
    Step.objects.create(goal=goal, book=emma, position=1, dropped=True)
    Step.objects.create(goal=goal, book=mort, position=2)
    other = Goal.objects.create(text="Read the classics")
    Step.objects.create(goal=other, book=emma)

    assert GoalRepository().get(goal.pk) == GoalDTO(
        goal_id=goal.pk,
        text=TEXT,
        steps=(
            StepDTO(book=_summary(dune), reason="First."),
            StepDTO(book=_summary(mort, "Terry Pratchett", "Neil Gaiman"), reason=""),
        ),
    )
    assert GoalRepository().summaries() == [
        GoalSummaryDTO(goal_id=goal.pk, text=TEXT, books=2),
        GoalSummaryDTO(goal_id=other.pk, text="Read the classics", books=1),
    ]
    assert GoalRepository().dropped(goal.pk) == {emma.pk}
    assert GoalRepository().dropped(other.pk) == set()


def test_a_goal_the_library_lacks_is_not_found():
    with pytest.raises(NotFoundError, match="The library has no goal 404"):
        GoalRepository().get(404)


def test_arranging_orders_the_path_and_gives_a_reason_to_a_new_book_only(goal, books):
    mort, dune, emma = books
    Step.objects.create(goal=goal, book=mort, position=0, reason="Kept.")
    Step.objects.create(goal=goal, book=emma, position=1, reason="Old.", dropped=True)

    GoalRepository().arrange(
        goal.pk,
        [dune.pk, emma.pk, mort.pk],
        reasons={dune.pk: "New.", mort.pk: "Not written."},
    )

    assert _steps(goal) == [
        (dune.pk, 0, "New.", False),
        (emma.pk, 1, "Old.", False),
        (mort.pk, 2, "Kept.", False),
    ]


@pytest.mark.parametrize("missing", ("goal", "book"))
def test_arranging_with_a_goal_or_a_book_the_library_lacks_changes_nothing(
    goal, books, *, missing
):
    mort, dune, _ = books
    Step.objects.create(goal=goal, book=mort, position=0)
    goal_id, order = (
        (404, [dune.pk, mort.pk]) if missing == "goal" else (goal.pk, [404, mort.pk])
    )

    with pytest.raises(NotFoundError):
        GoalRepository().arrange(goal_id, order, reasons={})

    assert _steps(goal) == [(mort.pk, 0, "", False)]


def test_a_dropped_book_leaves_the_path_and_is_remembered(goal, books):
    mort, dune, _ = books
    GoalRepository().arrange(goal.pk, [mort.pk, dune.pk], reasons={mort.pk: "Why."})

    GoalRepository().drop(goal.pk, mort.pk)

    assert _steps(goal) == [(mort.pk, 0, "Why.", True), (dune.pk, 1, "", False)]
    with pytest.raises(NotFoundError, match="is not on the path of goal"):
        GoalRepository().drop(goal.pk, mort.pk)
    with pytest.raises(NotFoundError):
        GoalRepository().drop(goal.pk, 404)


def test_the_catalog_holds_what_a_model_may_read_of_every_book(books):
    mort, dune, emma = books

    assert BookRepository().catalog() == [
        LibraryBookDTO(
            book_id=mort.pk,
            title="Mort",
            authors=("Terry Pratchett", "Neil Gaiman"),
            description="Death takes an apprentice.",
        ),
        LibraryBookDTO(book_id=dune.pk, title="Dune", authors=(), description=""),
        LibraryBookDTO(book_id=emma.pk, title="Emma", authors=(), description=""),
    ]


def test_a_merge_moves_a_place_on_a_path_unless_the_kept_book_has_one(books):
    kept, other, third = books
    moved, held, both = (Goal.objects.create(text=text) for text in "abc")
    Step.objects.create(goal=moved, book=other, position=4, reason="Moves.")
    Step.objects.create(goal=held, book=kept, position=1, reason="Stays.")
    Step.objects.create(goal=held, book=other, position=2, reason="Goes.")
    Step.objects.create(goal=both, book=third, position=0, dropped=True)
    Step.objects.create(goal=both, book=other, position=1, reason="On the path.")

    BookRepository().merge(kept.pk, [other.pk, third.pk])

    assert _steps(moved) == [(kept.pk, 4, "Moves.", False)]
    assert _steps(held) == [(kept.pk, 1, "Stays.", False)]
    assert _steps(both) == [(kept.pk, 1, "On the path.", False)]
