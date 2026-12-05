from typing import TYPE_CHECKING

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods

from erudite.gates.web.django.rendering import book_ids
from erudite.pacts import NotFoundError

if TYPE_CHECKING:
    from django.http import HttpResponse

    from erudite.gates.web.django.rendering import RootRequest


def _keep(request: RootRequest, selected: list[int]) -> HttpResponse:
    keep = request.POST.get("keep", "")
    if not keep.isdecimal() or int(keep) not in selected:
        msg = "The book to keep is not one of the selected books."
        raise Http404(msg)
    try:
        request.services.library.merge(int(keep), selected)
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    messages.success(request, _("The selected books are now this book."))
    return redirect("book", int(keep))


@require_http_methods(["GET", "POST"])
def merge(request: RootRequest) -> HttpResponse:
    """Show the selected books; a POST keeps one and merges the others into it."""
    # Each book once: a book named twice is still one book.
    selected = list(dict.fromkeys(book_ids(request.GET.getlist("book")) or ()))
    if len(selected) <= 1:
        messages.error(request, _("Select two or more books to merge."))
        return redirect("home")
    if request.method == "POST":
        return _keep(request, selected)
    try:
        books = [request.services.library.book(book_id) for book_id in selected]
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    return render(request, "erudite/pages/merge.html", {"books": books})
