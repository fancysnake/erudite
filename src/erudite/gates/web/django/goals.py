from typing import TYPE_CHECKING

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from erudite.pacts import PAGE_SIZES, BookListQuery, NotFoundError, PaidModelError

if TYPE_CHECKING:
    from django.http import HttpResponse

    from erudite.gates.web.django.rendering import RootRequest


@require_http_methods(["GET", "POST"])
def goals(request: RootRequest) -> HttpResponse:
    """List the goals; a POST adds the goal the user wrote and opens its page."""
    if request.method == "POST":
        if not (text := request.POST.get("text", "").strip()):
            messages.error(request, _("Write the goal in a sentence."))
            return redirect("goals")
        return redirect("goal", request.services.goals.create(text))
    context = {"goals": request.services.goals.goals()}
    return render(request, "erudite/pages/goals.html", context)


@require_GET
def goal(request: RootRequest, goal_id: int) -> HttpResponse:
    """Show the path of a goal, and the books a search finds to add to it."""
    try:
        found = request.services.goals.goal(goal_id)
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    query = request.GET.get("q", "").strip()
    # The first page of the book list: a longer one asks for a narrower search.
    asked = BookListQuery(query=query, page=1, size=PAGE_SIZES[0], done=(), todo=())
    context = {
        "goal": found,
        "query": query,
        "books": request.services.library.books(asked) if query else None,
        "on_path": {step.book.book_id for step in found.steps},
    }
    return render(request, "erudite/pages/goal.html", context)


# The model may need minutes. A transaction around the request would hold the
# write lock of the database for as long, and every other page would fail.
@transaction.non_atomic_requests
@require_POST
def goal_build(request: RootRequest, goal_id: int) -> HttpResponse:
    """Let the paid model add books to the path, and say how many it added."""
    try:
        added = request.services.goals.build(goal_id)
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    except PaidModelError as exc:
        messages.error(request, str(exc))
    else:
        note = ngettext(
            "The model added %(count)d book to the path.",
            "The model added %(count)d books to the path.",
            added,
        )
        messages.success(request, note % {"count": added})
    return redirect("goal", goal_id)


@require_POST
def goal_add(request: RootRequest, goal_id: int, *, book_id: int) -> HttpResponse:
    """Add the book to the end of the path."""
    try:
        request.services.goals.add(goal_id, book_id)
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    return redirect("goal", goal_id)


@require_POST
def goal_remove(request: RootRequest, goal_id: int, *, book_id: int) -> HttpResponse:
    """Take the book off the path."""
    try:
        request.services.goals.remove(goal_id, book_id)
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    return redirect("goal", goal_id)


@require_POST
def goal_move(request: RootRequest, goal_id: int, *, book_id: int) -> HttpResponse:
    """Move the book to the position the form names."""
    if not (position := request.POST.get("position", "")).isdecimal():
        msg = "The request names no position on the path."
        raise Http404(msg)
    try:
        request.services.goals.move(goal_id, book_id, position=int(position))
    except NotFoundError as exc:
        raise Http404(str(exc)) from exc
    return redirect("goal", goal_id)
