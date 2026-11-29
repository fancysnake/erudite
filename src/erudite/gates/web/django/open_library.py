from typing import TYPE_CHECKING

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from erudite.gates.web.django.queue import after as after_book
from erudite.gates.web.django.queue import book_ids, first_page
from erudite.pacts import NotFoundError, OpenLibraryError

if TYPE_CHECKING:
    from django.http import HttpResponse

    from erudite.gates.web.django.rendering import RootRequest

_TEMPLATE = "erudite/pages/open_library.html"
# The works found, which the page asks for once it shows.
_WORKS = "erudite/parts/works.html"


@require_GET
def open_library_queue(request: RootRequest) -> HttpResponse:
    """Open the picker for the first selected book; the rest wait in its queue."""
    if not (queue := book_ids(request.GET.getlist("book"))):
        messages.error(request, _("Select the books to find on Open Library."))
        return redirect("home")
    return redirect(first_page("open_library", queue))


def _pick(request: RootRequest, book_id: int, *, after: str) -> HttpResponse:
    try:
        request.services.works.pick(book_id, request.POST.get("work", ""))
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    except OpenLibraryError as exc:
        messages.error(request, str(exc))
        return redirect(request.get_full_path())
    messages.success(request, _("The picked work is written to the book."))
    return redirect(after)


@require_http_methods(["GET", "POST"])
def open_library(request: RootRequest, book_id: int) -> HttpResponse:
    """Show the picker of a book and the works found; a POST picks one of them."""
    if (queue := book_ids(request.GET.getlist("queue"))) is None:
        msg = "The queue holds an item that is not a book number."
        raise Http404(msg)
    after = after_book("open_library", book_id, queue=queue)
    if request.method == "POST":
        return _pick(request, book_id, after=after)
    # The page shows at once; HTMX then asks for the works, and only that
    # request waits for Open Library.
    asks_for_works = bool(request.headers.get("HX-Request"))
    try:
        candidates = request.services.works.candidates(
            book_id, request.GET.get("q"), search=asks_for_works
        )
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    if asks_for_works:
        return render(request, _WORKS, {"candidates": candidates})
    context = {"candidates": candidates, "queue": queue, "after": after}
    return render(request, _TEMPLATE, context)
