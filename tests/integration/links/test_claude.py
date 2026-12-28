import json

import pytest

from erudite.links.paid_model.claude import ClaudeModel
from erudite.pacts import LibraryBookDTO, PaidModelError

GOAL = "Become a software architect"
BOOKS = [
    LibraryBookDTO(
        book_id=1,
        title="Żółć",
        authors=("A", "B"),
        description="Two lines\nof description.",
    ),
    LibraryBookDTO(book_id=2, title="Dune", authors=(), description=""),
]


def _model():
    return ClaudeModel(model="claude-opus-5-5")


def test_the_model_gives_the_books_of_the_path_with_their_reasons(paid_model):
    paid_model.books = [
        {"book_id": 2, "reason": "First."},
        {"book_id": "1", "reason": "A number as text."},
        {"book_id": 1},
        "Dune",
        {"book_id": 1, "reason": "Then."},
    ]

    assert _model().path(GOAL, BOOKS) == [
        {"book_id": 2, "reason": "First."},
        {"book_id": 1, "reason": "Then."},
    ]


def test_the_goal_and_what_a_book_may_send_go_to_the_claude_api(paid_model):
    _model().path(GOAL, BOOKS)

    assert paid_model.paths == ["/v1/messages"]
    assert paid_model.keys == ["Bearer a-test-key"]
    (sent,) = paid_model.sent
    assert "reading path" in sent.pop("system")
    (message,) = sent.pop("messages")
    library, goal = message.pop("content")
    assert message == {"role": "user"}
    assert library.pop("text").splitlines() == [
        (
            '{"id": 1, "title": "Żółć", "authors": ["A", "B"],'
            ' "description": "Two lines\\nof description."}'
        ),
        '{"id": 2, "title": "Dune", "authors": []}',
    ]
    assert library == {"type": "text", "cache_control": {"type": "ephemeral"}}
    assert goal == {"type": "text", "text": f"Goal: {GOAL}"}
    answer = sent.pop("output_config")
    assert answer.pop("effort") == "high"
    schema = answer["format"]["schema"]
    assert answer == {"format": {"type": "json_schema", "schema": schema}}
    assert schema["properties"]["books"]["items"]["required"] == ["book_id", "reason"]
    assert sent == {"model": "claude-opus-5-5", "max_tokens": 16000}


def test_an_error_of_the_api_is_an_error_that_names_the_model(paid_model):
    paid_model.status = 400

    with pytest.raises(
        PaidModelError, match=r"claude-opus-5-5 gave no answer: .*No such model"
    ):
        _model().path(GOAL, BOOKS)


@pytest.mark.parametrize("stop_reason", ("max_tokens", "refusal"))
def test_an_answer_that_stopped_early_is_an_error(paid_model, stop_reason):
    paid_model.stop_reason = stop_reason

    with pytest.raises(PaidModelError, match=rf"stopped early: {stop_reason}\."):
        _model().path(GOAL, BOOKS)


@pytest.mark.parametrize(
    ("text", "message"),
    (
        ("Here is the path.", "an answer that cannot be read"),
        ("", "an answer that cannot be read"),
        (json.dumps(["books"]), "an answer of an unknown shape"),
        (json.dumps({"books": "none"}), "an answer of an unknown shape"),
    ),
)
def test_an_answer_that_is_no_path_is_an_error(paid_model, text, *, message):
    paid_model.text = text

    with pytest.raises(PaidModelError, match=message):
        _model().path(GOAL, BOOKS)
