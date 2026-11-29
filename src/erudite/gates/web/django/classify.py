from typing import TYPE_CHECKING

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_GET, require_http_methods

from erudite.gates.web.django.queue import after as after_book
from erudite.gates.web.django.queue import book_ids, first_page
from erudite.pacts import ClassifyOutcome, LocalModelError, NotFoundError

if TYPE_CHECKING:
    from django.http import HttpResponse

    from erudite.gates.web.django.rendering import RootRequest
    from erudite.pacts import DecisionDTO

_TEMPLATE = "erudite/pages/classify.html"
# The decision of the book, which the page asks for once it shows.
_DECISION = "erudite/parts/decision.html"
_LABELS = {
    "title": gettext_lazy("Title"),
    "authors": gettext_lazy("Authors"),
    "isbn10": gettext_lazy("ISBN-10"),
    "isbn13": gettext_lazy("ISBN-13"),
    "series": gettext_lazy("Series"),
    "series_position": gettext_lazy("Position in series"),
}
# What the page says when a run leaves no decision to take.
_NOTES = {
    ClassifyOutcome.NOTHING_NEW: gettext_lazy(
        "The model read what the book holds already. Nothing changes."
    ),
    ClassifyOutcome.NO_FILE: gettext_lazy("The book has no file to read."),
    ClassifyOutcome.NO_TEXT: gettext_lazy(
        "No file of the book gives text to read; its pages may be images."
    ),
}


def _shown(value: str | tuple[str, ...]) -> str:
    return (value if isinstance(value, str) else ", ".join(value)) or "—"


def _rows(decision: DecisionDTO) -> list[tuple[str, str, str, str]]:
    """Return one row for each proposed field: name, label, held and proposed."""
    return [
        (
            change.name,
            str(_LABELS[change.name]),
            _shown(change.held),
            _shown(change.proposed),
        )
        for change in decision.changes
    ]


@require_GET
def classify_queue(request: RootRequest) -> HttpResponse:
    """Open the page of the first selected book; the rest wait in its queue."""
    if not (queue := book_ids(request.GET.getlist("book"))):
        messages.error(request, _("Select the books to classify from their files."))
        return redirect("home")
    return redirect(first_page("classify", queue))


def _read(request: RootRequest, book_id: int) -> HttpResponse:
    """Let the model read the book's file, and show the decision it leaves."""
    services = request.services.classification
    note = failure = ""
    try:
        outcome = services.classify(book_id)
    except LocalModelError as exc:
        failure = str(exc)
    else:
        note = str(_NOTES.get(outcome, ""))
    decision = services.decision(book_id)
    context = {
        "decision": decision,
        "rows": _rows(decision),
        "note": note,
        "failure": failure,
    }
    return render(request, _DECISION, context)


def _decide(request: RootRequest, book_id: int, *, after: str) -> HttpResponse:
    try:
        request.services.classification.decide(book_id, request.POST.getlist("accept"))
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    messages.success(request, _("The accepted fields are written to the book."))
    return redirect(after)


# The model may need minutes. A transaction around the request would hold the
# write lock of the database for as long, and every other page would fail.
@transaction.non_atomic_requests
@require_http_methods(["GET", "POST"])
def classify(request: RootRequest, book_id: int) -> HttpResponse:
    """Show the decision of a book; a POST of the page asks the model or decides.

    The page shows at once. HTMX then posts for the decision, and only that
    request waits for the model. The form of the decision posts what the user
    accepts.
    """
    if (queue := book_ids(request.GET.getlist("queue"))) is None:
        msg = "The queue holds an item that is not a book number."
        raise Http404(msg)
    after = after_book("classify", book_id, queue=queue)
    try:
        decision = request.services.classification.decision(book_id)
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    if request.method == "GET":
        context = {
            "decision": decision,
            "rows": _rows(decision),
            "queue": queue,
            "after": after,
        }
        return render(request, _TEMPLATE, context)
    if request.headers.get("HX-Request"):
        return _read(request, book_id)
    return _decide(request, book_id, after=after)
