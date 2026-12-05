"""What every view shares: the typed request and the reading of book ids."""

from typing import TYPE_CHECKING

from django.http import HttpRequest

if TYPE_CHECKING:
    from erudite.pacts import ServicesProtocol


class RootRequest(HttpRequest):
    """For typing only; the middleware sets `services` on the real request."""

    services: ServicesProtocol


def book_ids(values: list[str]) -> list[int] | None:
    """Return the values as book ids; `None` if one is no number."""
    if not all(value.isdecimal() for value in values):
        return None
    return [int(value) for value in values]
