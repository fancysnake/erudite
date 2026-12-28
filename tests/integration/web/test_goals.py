from http import HTTPStatus

import pytest
from django.contrib.messages import get_messages

from erudite.links.db.django.models import Author, Book, Goal, Step
from erudite.pacts import GoalSummaryDTO

pytestmark = pytest.mark.django_db

LIST = ["erudite/pages/goals.html", "erudite/base.html"]
PAGE = ["erudite/pages/goal.html", "erudite/base.html"]
TEXT = "Become a software architect"


@pytest.fixture(name="goal")
def goal_fixture():
    return Goal.objects.create(text=TEXT)


@pytest.fixture(name="books")
def books_fixture():
    """Return three books; the first has an author and a description."""
    books = [Book.objects.create(title=title) for title in ("Mort", "Dune", "Emma")]
    books[0].credits.create(author=Author.objects.create(name="Terry Pratchett"))
    Book.objects.filter(pk=books[0].pk).update(description="Death takes an apprentice.")
    return books


def _path(goal, *books):
    for position, book in enumerate(books):
        Step.objects.create(
            goal=goal, book=book, position=position, reason=f"Why {book.title}."
        )


def _order(goal):
    steps = Step.objects.filter(goal=goal, dropped=False)
    return list(steps.values_list("book__title", flat=True))


def _url(goal, *parts):
    return "".join([f"/goals/{goal.pk}/", *parts])


def _step(goal, book, *, action):
    return _url(goal, f"books/{book.pk}/{action}/")


def _messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_the_list_of_goals_is_empty_before_the_first_goal(browser):
    response = browser.get("/goals/")

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == LIST
    assert response.context["goals"] == ()
    assert "No goals yet." in response.text
    assert 'name="text"' in response.text
    assert '<a href="/goals/">Goals</a>' in response.text
    assert '<a href="/">Library</a>' in response.text


def test_the_list_shows_each_goal_with_the_number_of_books_on_its_path(
    browser, goal, *, books
):
    _path(goal, books[0])
    other = Goal.objects.create(text="Read the classics")
    _path(other, *books[:2])

    response = browser.get("/goals/")

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == LIST
    assert response.context["goals"] == (
        GoalSummaryDTO(goal_id=goal.pk, text=TEXT, books=1),
        GoalSummaryDTO(goal_id=other.pk, text="Read the classics", books=2),
    )
    assert f'<a href="/goals/{goal.pk}/"><strong>{TEXT}</strong></a>' in response.text
    assert "1 book on the path." in response.text
    assert "2 books on the path." in response.text
    assert "No goals yet." not in response.text


def test_a_written_goal_is_stored_and_its_page_opens(browser):
    response = browser.post("/goals/", {"text": f"  {TEXT} "})

    goal = Goal.objects.get()
    assert goal.text == TEXT
    assert response.status_code == HTTPStatus.FOUND
    assert response.url == f"/goals/{goal.pk}/"


@pytest.mark.parametrize("data", ({}, {"text": "  "}))
def test_a_goal_without_text_is_not_stored(browser, data):
    response = browser.post("/goals/", data)

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == "/goals/"
    assert _messages(response) == ["Write the goal in a sentence."]
    assert not Goal.objects.exists()


def test_the_page_of_a_new_goal_offers_the_model_and_a_search(browser, goal):
    response = browser.get(_url(goal))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == PAGE
    assert response.context["goal"] == browser.get(_url(goal)).context["goal"]
    assert response.context["goal"].steps == ()
    assert not response.context["query"]
    assert response.context["books"] is None
    assert response.context["on_path"] == set()
    assert f"<h1>{TEXT}</h1>" in response.text
    assert f'action="/goals/{goal.pk}/build/"' in response.text
    assert "Ask Claude for books" in response.text
    assert "paid by the request" in response.text
    assert "No book on the path yet." in response.text
    assert "No book matches the search." not in response.text
    assert '<a href="/goals/">Back to the goals</a>' in response.text


def test_the_page_shows_the_path_in_order_with_the_ways_to_change_it(
    browser, goal, *, books
):
    mort, dune, emma = books
    _path(goal, dune, mort, emma)
    Step.objects.filter(book=emma).update(reason="")

    response = browser.get(_url(goal))

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == PAGE
    steps = response.context["goal"].steps
    assert [(step.book.title, step.reason) for step in steps] == [
        ("Dune", "Why Dune."),
        ("Mort", "Why Mort."),
        ("Emma", ""),
    ]
    assert response.context["on_path"] == {mort.pk, dune.pk, emma.pk}
    text = response.text
    assert text.index("Why Dune.") < text.index("Why Mort.")
    assert f'<a href="/books/{mort.pk}/"><strong>Mort</strong></a>' in text
    assert "Terry Pratchett" in text
    assert text.count("<p>Why ") == 2
    removes = [
        text.count(f'action="{_step(goal, book, action="remove")}"') for book in books
    ]
    assert removes == [1, 1, 1]
    # The first book has no way up, the last none down.
    assert text.count('name="position" value="0"') == 1
    assert text.count('name="position" value="1"') == 2
    assert text.count('name="position" value="2"') == 1
    assert "No book on the path yet." not in text


def test_the_page_of_a_goal_the_library_lacks_is_not_found(browser):
    assert browser.get("/goals/404/").status_code == HTTPStatus.NOT_FOUND


def test_a_search_finds_books_to_add_and_marks_the_ones_on_the_path(
    browser, goal, *, books
):
    mort, dune, _ = books
    Book.objects.filter(pk=dune.pk).update(series="Mortal Engines")
    _path(goal, mort)

    response = browser.get(_url(goal), {"q": " mort "})

    assert response.status_code == HTTPStatus.OK
    assert [t.name for t in response.templates] == PAGE
    assert response.context["query"] == "mort"
    assert [book.title for book in response.context["books"].books] == ["Dune", "Mort"]
    assert 'value="mort"' in response.text
    assert response.text.count("On the path.") == 1
    assert response.text.count('/add/"') == 1
    assert f'action="{_step(goal, dune, action="add")}">' in response.text
    assert "Narrow the search" not in response.text


def test_a_search_says_when_it_finds_nothing_or_more_than_it_shows(browser, goal):
    Book.objects.bulk_create(Book(title=f"Volume {number}") for number in range(12))

    none = browser.get(_url(goal), {"q": "Mort"})
    many = browser.get(_url(goal), {"q": "Volume"})

    assert none.context["books"].total == 0
    assert "No book matches the search." in none.text
    assert many.context["books"].total == 12
    assert "The first 10 of 12 books. Narrow the search to see the rest." in many.text
    assert many.text.count('/add/"') == 10


def test_the_model_reads_the_library_and_its_books_go_on_the_path(
    browser, goal, *, books, paid_model
):
    mort, dune, emma = books
    _path(goal, emma)
    paid_model.books = [
        {"book_id": dune.pk, "reason": "The foundation."},
        {"book_id": emma.pk, "reason": "Another reason."},
        {"book_id": mort.pk, "reason": "Then this."},
        {"book_id": 404, "reason": "Invented."},
    ]

    response = browser.post(_url(goal, "build/"))

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == _url(goal)
    assert _messages(response) == ["The model added 2 books to the path."]
    assert list(
        Step.objects.filter(goal=goal).values_list("book__title", "reason", "dropped")
    ) == [
        ("Dune", "The foundation.", False),
        ("Emma", "Why Emma.", False),
        ("Mort", "Then this.", False),
    ]
    (sent,) = paid_model.sent
    assert sent["model"] == "claude-opus-5-5"
    library, asked = sent["messages"][0]["content"]
    assert library["text"].splitlines() == [
        (
            f'{{"id": {mort.pk}, "title": "Mort", "authors": ["Terry Pratchett"],'
            ' "description": "Death takes an apprentice."}'
        ),
        f'{{"id": {dune.pk}, "title": "Dune", "authors": []}}',
        f'{{"id": {emma.pk}, "title": "Emma", "authors": []}}',
    ]
    assert asked["text"] == f"Goal: {TEXT}"


def test_a_second_run_leaves_a_removed_book_off_the_path(
    browser, goal, *, books, paid_model
):
    mort, dune, _ = books
    _path(goal, mort, dune)
    browser.post(_step(goal, mort, action="remove"))
    paid_model.books = [{"book_id": mort.pk, "reason": "Again."}]

    response = browser.post(_url(goal, "build/"))

    assert _messages(response) == ["The model added 0 books to the path."]
    assert _order(goal) == ["Dune"]


def test_a_run_says_when_the_model_gives_no_answer(browser, goal, *, books, paid_model):
    _path(goal, books[0])
    paid_model.status = 400

    response = browser.post(_url(goal, "build/"))

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == _url(goal)
    (message,) = _messages(response)
    assert message.startswith("The model claude-opus-5-5 gave no answer:")
    assert _order(goal) == ["Mort"]
    assert "gave no answer" in browser.get(response.url).text


def test_a_run_for_a_goal_the_library_lacks_is_not_found(browser, paid_model):
    response = browser.post("/goals/404/build/")

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert not paid_model.sent


def test_a_run_and_a_change_of_the_path_need_a_post(browser, goal, *, books):
    assert browser.get(_url(goal, "build/")).status_code == (
        HTTPStatus.METHOD_NOT_ALLOWED
    )
    for action in ("add", "remove", "move"):
        response = browser.get(_step(goal, books[0], action=action))
        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED


def test_the_user_adds_moves_and_removes_books_of_the_path(browser, goal, *, books):
    mort, dune, emma = books
    _path(goal, mort, dune)

    added = browser.post(_step(goal, emma, action="add"))
    assert added.status_code == HTTPStatus.FOUND
    assert added.url == _url(goal)
    assert _order(goal) == ["Mort", "Dune", "Emma"]

    browser.post(_step(goal, emma, action="add"))
    assert _order(goal) == ["Mort", "Dune", "Emma"]

    moved = browser.post(_step(goal, emma, action="move"), {"position": "0"})
    assert moved.url == _url(goal)
    assert _order(goal) == ["Emma", "Mort", "Dune"]

    removed = browser.post(_step(goal, mort, action="remove"))
    assert removed.url == _url(goal)
    assert _order(goal) == ["Emma", "Dune"]

    browser.post(_step(goal, mort, action="add"))
    assert _order(goal) == ["Emma", "Dune", "Mort"]
    assert Step.objects.get(book=mort).reason == "Why Mort."


@pytest.mark.parametrize(
    ("book", "action", "data"),
    (
        ("on", "move", {}),
        ("on", "move", {"position": "up"}),
        ("on", "move", {"position": "-1"}),
        ("off", "move", {"position": "0"}),
        ("off", "remove", {}),
        ("none", "add", {}),
    ),
)
def test_a_change_the_path_cannot_take_is_not_found(
    browser, goal, *, books, book, action, data
):
    mort, dune, _ = books
    _path(goal, mort)
    url = {
        "on": _step(goal, mort, action=action),
        "off": _step(goal, dune, action=action),
    }.get(book, _url(goal, f"books/404/{action}/"))

    response = browser.post(url, data)

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert _order(goal) == ["Mort"]


@pytest.mark.parametrize("action", ("add", "remove", "move"))
def test_a_change_for_a_goal_the_library_lacks_is_not_found(browser, *, books, action):
    response = browser.post(
        f"/goals/404/books/{books[0].pk}/{action}/", {"position": "0"}
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert not Step.objects.exists()
