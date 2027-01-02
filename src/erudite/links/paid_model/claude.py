"""Claude, asked over the Claude API: the one model that is not on this machine."""

import json
from typing import TYPE_CHECKING, override

from anthropic import Anthropic, AnthropicError

from erudite.pacts import PaidModelError, PaidModelProtocol, StepData

if TYPE_CHECKING:
    from anthropic.types import JSONOutputFormatParam

    from erudite.pacts import LibraryBookDTO

type _Json = dict[str, _Json] | list[_Json] | str | int | float | None

_TASK = (
    "You build a reading path for a goal that a reader wrote. The first message"
    " part lists the reader's library, one book per line, as JSON with the id,"
    " the title, the authors and, where known, a description. The second part"
    " is the goal. Select the books of the library that serve the goal and"
    " give them in the order to read them, the foundations first. Select only"
    " books of the library, each by its id, and each once. For each book give"
    " the reason it serves the goal at this place of the path, in one line."
    " Give no book when none of the library serves the goal."
)
_ANSWER: JSONOutputFormatParam = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "books": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "book_id": {"type": "integer"},
                        "reason": {"type": "string"},
                    },
                    "required": ["book_id", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["books"],
        "additionalProperties": False,
    },
}
# Room for the reasoning of the model and a path of some hundred books.
_MAX_TOKENS = 16000


def _line(book: LibraryBookDTO) -> str:
    fields: dict[str, _Json] = {
        "id": book.book_id,
        "title": book.title,
        "authors": list(book.authors),
    }
    if book.description:
        fields["description"] = book.description
    return json.dumps(fields, ensure_ascii=False)


# An answer is read field by field: a field of another type counts as absent.
def _fields(value: _Json) -> dict[str, _Json]:
    return value if isinstance(value, dict) else {}


class ClaudeModel(PaidModelProtocol):
    """Sends the goal and the title, authors and description of each book.

    The client takes the credentials of the `ant auth login` sign-in, or the
    API key of the environment when one is set.
    """

    def __init__(self, *, model: str) -> None:
        self._model = model

    def _answer(self, goal: str, books: list[LibraryBookDTO]) -> str:
        library = "\n".join(_line(book) for book in books)
        try:
            answer = Anthropic().messages.create(
                model=self._model,
                max_tokens=_MAX_TOKENS,
                output_config={"effort": "high", "format": _ANSWER},
                system=_TASK,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            # The library is the same for every goal: a second
                            # goal within minutes reads it from the cache.
                            {
                                "type": "text",
                                "text": library,
                                "cache_control": {"type": "ephemeral"},
                            },
                            {"type": "text", "text": f"Goal: {goal}"},
                        ],
                    }
                ],
            )
        except AnthropicError as exc:
            msg = f"The model {self._model} gave no answer: {exc}"
            raise PaidModelError(msg) from exc
        if answer.stop_reason != "end_turn":
            msg = f"The model {self._model} stopped early: {answer.stop_reason}."
            raise PaidModelError(msg)
        return next(
            (block.text for block in answer.content if block.type == "text"), ""
        )

    @override
    def path(self, goal: str, books: list[LibraryBookDTO]) -> list[StepData]:
        try:
            found: _Json = json.loads(self._answer(goal, books))
        except ValueError as exc:
            msg = f"The model {self._model} gave an answer that cannot be read."
            raise PaidModelError(msg) from exc
        if not isinstance(steps := _fields(found).get("books"), list):
            msg = f"The model {self._model} gave an answer of an unknown shape."
            raise PaidModelError(msg)
        return [
            StepData(book_id=book_id, reason=reason)
            for step in steps
            if isinstance(book_id := _fields(step).get("book_id"), int)
            and isinstance(reason := _fields(step).get("reason"), str)
        ]
