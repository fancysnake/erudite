"""The selected books a page works through one by one, the rest in its address."""

from django.urls import reverse


def book_ids(values: list[str]) -> list[int] | None:
    """Return the values of a queue as book ids; `None` if one is no number."""
    if not all(value.isdecimal() for value in values):
        return None
    return [int(value) for value in values]


def first_page(page: str, queue: list[int]) -> str:
    """Return the page of the first book; the rest of the queue waits in it."""
    first, *rest = queue
    return reverse(page, args=[first], query={"queue": rest})


def next_page(page: str, book_id: int, *, queue: list[int]) -> str:
    """Where a finished or skipped book leads: the next of the queue, or the book."""
    if not queue:
        return reverse("book", args=[book_id])
    return first_page(page, queue)
