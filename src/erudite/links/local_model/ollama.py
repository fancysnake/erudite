"""A model that Ollama runs on this machine, asked over local HTTP."""

import json
from typing import TYPE_CHECKING, override
from urllib.request import Request, urlopen

from erudite.pacts import BookFieldsData, LocalModelError, LocalModelProtocol

if TYPE_CHECKING:
    from http.client import HTTPResponse

type _Json = dict[str, _Json] | list[_Json] | str | int | float | None

# A model on a processor, loaded for its first answer, may need minutes.
_TIMEOUT = 300
_TASK = (
    "You read the first and the last pages of a book. Give the title of the"
    " book and the names of its authors, as the pages print them. Leave out"
    " the subtitle, the publisher, translators and editors. Give an empty"
    " title and no author when the pages do not name them."
)
_ANSWER: _Json = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "authors": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "authors"],
}
# Ollama's own temperature makes a small model invent or repeat text; a small
# model can also loop, so the answer has an end. The default context is too
# short for the pages.
_OPTIONS: _Json = {"temperature": 0, "num_predict": 300, "num_ctx": 8192}


# An answer is read field by field: a field of another type counts as absent.
def _fields(value: _Json) -> dict[str, _Json]:
    return value if isinstance(value, dict) else {}


class OllamaModel(LocalModelProtocol):
    """Sends page text to `host` only, which is this machine by default."""

    def __init__(self, *, host: str, model: str) -> None:
        self._host = host
        self._model = model

    def _post(self, body: dict[str, _Json]) -> bytes:
        # `urlopen` is typed as `Any`: the declaration gives the answer its type.
        answer: HTTPResponse
        with urlopen(
            Request(
                f"http://{self._host}/api/chat",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            ),
            timeout=_TIMEOUT,
        ) as answer:
            return answer.read()

    def _answer(self, pages: str) -> bytes:
        body: dict[str, _Json] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": _TASK},
                {"role": "user", "content": pages},
            ],
            "stream": False,
            "format": _ANSWER,
            "options": _OPTIONS,
        }
        try:
            return self._post(body)
        except OSError as exc:
            msg = f"The model {self._model} at {self._host} gave no answer: {exc}"
            raise LocalModelError(msg) from exc

    def _json(self, text: bytes | str) -> _Json:
        try:
            found: _Json = json.loads(text)
        except ValueError as exc:
            msg = f"The model {self._model} gave an answer that cannot be read."
            raise LocalModelError(msg) from exc
        return found

    @override
    def details(self, pages: str) -> BookFieldsData:
        answer = _fields(self._json(self._answer(pages)))
        # The answer of the model is itself JSON, in a text field.
        content = _fields(answer.get("message")).get("content")
        found = _fields(self._json(content if isinstance(content, str) else ""))
        title, authors = found.get("title"), found.get("authors")
        if not isinstance(title, str) or not isinstance(authors, list):
            msg = f"The model {self._model} gave an answer of an unknown shape."
            raise LocalModelError(msg)
        return BookFieldsData(
            title=" ".join(title.split()),
            authors=[name for name in authors if isinstance(name, str)],
        )
