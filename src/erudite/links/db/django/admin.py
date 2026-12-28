"""Admin registrations (django-unfold), model-coupled by design."""

from typing import TYPE_CHECKING, Protocol, override, runtime_checkable

from django.contrib import admin
from django.db.models import Count
from django.forms import fields_for_model
from django.urls import reverse
from django.utils.html import format_html_join
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _

from erudite.links.db.django.models import (
    Author,
    Book,
    BookAuthor,
    Decision,
    Goal,
    IgnoredExtension,
    RawBook,
    Step,
    Sync,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

    from django.db.models import QuerySet
    from django.http import HttpRequest
    from django.utils.safestring import SafeString

    # Unfold's admin classes are Django's, restyled; type-check against Django's.
    AuthorAdminBase = admin.ModelAdmin[Author]
    BookAdminBase = admin.ModelAdmin[Book]
    RawBookAdminBase = admin.ModelAdmin[RawBook]
    IgnoredExtensionAdminBase = admin.ModelAdmin[IgnoredExtension]
    DecisionAdminBase = admin.ModelAdmin[Decision]
    SyncAdminBase = admin.ModelAdmin[Sync]
    BookAuthorInlineBase = admin.TabularInline[BookAuthor, Book]
    GoalAdminBase = admin.ModelAdmin[Goal]
    StepInlineBase = admin.TabularInline[Step, Goal]
else:
    from unfold.admin import ModelAdmin, TabularInline

    AuthorAdminBase = BookAdminBase = RawBookAdminBase = ModelAdmin
    IgnoredExtensionAdminBase = DecisionAdminBase = SyncAdminBase = ModelAdmin
    BookAuthorInlineBase = StepInlineBase = TabularInline
    GoalAdminBase = ModelAdmin


@runtime_checkable
class _CountedAuthor(Protocol):
    """An author from `AuthorAdmin.get_queryset`, which annotates the count."""

    book_count: int


_LINK = '<a href="{}" class="text-primary-600 dark:text-primary-500 underline">{}</a>'


def _links(page: str, rows: Iterable[Author | Book], *, separator: str) -> SafeString:
    """Link each row to its change page in the admin."""
    return format_html_join(
        separator,
        _LINK,
        (
            (reverse(f"admin:erudite_db_{page}_change", args=[row.pk]), row)
            for row in rows
        ),
    )


@admin.display(description=_("books"), ordering="book_count")
def _book_count(author: Author) -> str:
    if not isinstance(author, _CountedAuthor):
        msg = "The author needs the book count from AuthorAdmin.get_queryset."
        raise TypeError(msg)
    return str(author.book_count)


@admin.register(Author)
class AuthorAdmin(AuthorAdminBase):
    list_display = ("name", _book_count)
    search_fields = ("name",)

    # The form options take a field by name only, so the links are a method.
    @staticmethod
    @admin.display(description=_("books"))
    def book_links(author: Author) -> SafeString:
        return _links("book", author.books.all(), separator="\n")

    fields = ("name", book_links.__name__)
    readonly_fields = (book_links.__name__,)

    @override
    def get_queryset(self, request: HttpRequest) -> QuerySet[Author]:
        # The books column sorts by this count.
        return super().get_queryset(request).annotate(book_count=Count("books"))


class BookAuthorInline(BookAuthorInlineBase):
    model = BookAuthor
    extra = 0
    autocomplete_fields = ("author",)


@admin.display(description=_("authors"))
def _author_links(book: Book) -> SafeString:
    authors = (credit.author for credit in book.credits.all())
    return _links("author", authors, separator=", ")


@admin.register(Book)
class BookAdmin(BookAdminBase):
    list_display = ("title", _author_links, "series", "series_position", "status")
    # A book from a file that names no author has none: the filter finds those.
    list_filter = ("status", ("credits", admin.EmptyFieldListFilter))
    search_fields = ("title", "authors__name", "series", "isbn10", "isbn13")
    inlines = (BookAuthorInline,)

    @override
    def get_queryset(self, request: HttpRequest) -> QuerySet[Book]:
        return super().get_queryset(request).prefetch_related("credits__author")


@admin.display(description=_("authors"))
def _author_names(raw_book: RawBook) -> str:
    return ", ".join(raw_book.authors)


@admin.register(RawBook)
class RawBookAdmin(RawBookAdminBase):
    list_display = ("title", _author_names, "source", "path", "book")
    list_filter = ("source",)
    search_fields = ("title", "authors", "isbn10", "isbn13", "path")
    # Only a source writes a raw book; the user edits the book.
    readonly_fields = tuple(fields_for_model(RawBook))

    @override
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False


@admin.register(Sync)
class SyncAdmin(SyncAdminBase):
    list_display = ("book", "sync_type", "time")
    list_filter = ("sync_type", "time")
    search_fields = ("book__title",)


@admin.register(IgnoredExtension)
class IgnoredExtensionAdmin(IgnoredExtensionAdminBase):
    search_fields = ("extension",)


def _label(name: str) -> str:
    return str(capfirst(getattr(Book, name).field.verbose_name))


@admin.display(description=_("proposed fields"))
def _proposed_fields(decision: Decision) -> str:
    return ", ".join(_label(name) for name in decision.proposed)


@admin.register(Decision)
class DecisionAdmin(DecisionAdminBase):
    list_display = ("book", _proposed_fields)
    search_fields = ("book__title",)
    # The page of the app decides; the admin shows the table.
    readonly_fields = tuple(fields_for_model(Decision))

    # Only a classification makes a decision.
    @override
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False


class StepInline(StepInlineBase):
    model = Step
    extra = 0
    autocomplete_fields = ("book",)


@admin.register(Goal)
class GoalAdmin(GoalAdminBase):
    search_fields = ("text",)
    inlines = (StepInline,)
