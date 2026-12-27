import json
from urllib.error import HTTPError, URLError

import pytest

from erudite.links.local_model.ollama import OllamaModel
from erudite.pacts import LocalModelError

PAGES = "DUNE Frank Herbert"


def _model():
    return OllamaModel(host="localhost:11434", model="gemma3:4b")


def test_the_model_gives_the_title_and_the_authors_it_reads(local_model):
    local_model.details = {"title": " Good \n Omens ", "authors": ["A", 7, "B"]}

    assert _model().details(PAGES) == {"title": "Good Omens", "authors": ["A", "B"]}


def test_the_pages_go_to_ollama_on_this_machine_with_the_shape_of_the_answer(
    local_model,
):
    _model().details(PAGES)

    (request,) = local_model.requests
    assert request.full_url == "http://localhost:11434/api/chat"
    assert request.get_method() == "POST"
    assert request.header_items() == [("Content-type", "application/json")]
    assert local_model.timeouts == [300]
    (sent,) = local_model.sent
    system, user = sent.pop("messages")
    assert system["role"] == "system"
    assert "title" in system["content"]
    assert user == {"role": "user", "content": PAGES}
    answer = sent.pop("format")
    assert answer["type"] == "object"
    assert answer["required"] == ["title", "authors"]
    assert set(answer["properties"]) == {"title", "authors"}
    assert sent == {
        "model": "gemma3:4b",
        "stream": False,
        "options": {"temperature": 0, "num_predict": 300, "num_ctx": 8192},
    }


@pytest.mark.parametrize(
    "error",
    (
        URLError("Connection refused"),
        HTTPError("http://localhost:11434/api/chat", 404, "Not Found", None, None),
    ),
)
def test_no_answer_from_ollama_is_an_error_that_names_the_model(local_model, error):
    local_model.error = error

    with pytest.raises(
        LocalModelError, match=r"gemma3:4b at localhost:11434 gave no answer"
    ):
        _model().details(PAGES)


@pytest.mark.parametrize(
    "body",
    (
        b"<html>",
        b"[]",
        b"{}",
        json.dumps({"message": {"content": 5}}).encode(),
        json.dumps({"message": {"content": "Dune, by Frank Herbert"}}).encode(),
    ),
)
def test_an_answer_that_is_not_the_asked_json_is_an_error(local_model, body):
    local_model.body = body

    with pytest.raises(LocalModelError, match="cannot be read"):
        _model().details(PAGES)


@pytest.mark.parametrize(
    "content", ("[]", '{"title": "Dune"}', '{"title": 5, "authors": []}')
)
def test_an_answer_without_a_title_and_authors_is_an_error(local_model, content):
    local_model.content = content

    with pytest.raises(LocalModelError, match="unknown shape"):
        _model().details(PAGES)
