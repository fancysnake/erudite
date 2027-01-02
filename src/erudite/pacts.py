"""Contracts between layers: protocols, DTOs, errors."""

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal, NotRequired, Protocol, TypedDict

if TYPE_CHECKING:
    import datetime as dt
    from collections.abc import Collection, Iterable
    from contextlib import AbstractContextManager
    from pathlib import Path


class ReadingStatus(StrEnum):
    TO_READ = "to_read"
    MUST_READ = "must_read"
    READING = "reading"
    READ = "read"
    DID_NOT_FINISH = "did_not_finish"


class GoodreadsExportError(Exception):
    """The file cannot be read as a Goodreads library export."""


class NotFoundError(Exception):
    """The library does not hold what was asked for."""


class OpenLibraryError(Exception):
    """Open Library gave no answer, or one that cannot be read."""


class DownloadError(Exception):
    """A file cannot be downloaded."""


class LocalModelError(Exception):
    """The local model gave no answer, or one that cannot be read."""


class PaidModelError(Exception):
    """The paid model gave no answer, or one that cannot be read."""


class BookSource(StrEnum):
    GOODREADS = "goodreads"
    FILE = "file"


class SyncType(StrEnum):
    """What gave values to a book. The first two are the values of `BookSource`.

    A classification has its entry once it reached the files of the book,
    whatever it proposed.
    """

    GOODREADS = "goodreads"
    FILE = "file"
    OPEN_LIBRARY = "open_library"
    CLASSIFICATION = "classification"


class BookListQuery(TypedDict):
    """What the user asks the book list for.

    A book is listed when every sync of `done` reached it and no sync of `todo`
    did.
    """

    query: str
    page: int
    size: int
    done: tuple[SyncType, ...]
    todo: tuple[SyncType, ...]


class RawBookData(TypedDict):
    """One book as a source gives it; a field the source does not have is left out.

    `key` is the name the source has for the book: a Goodreads id, the content
    hash of a file. `status` is only the first value of the book in the app.
    """

    source: BookSource
    key: str
    title: str
    authors: list[str]
    path: NotRequired[Path]
    isbn10: NotRequired[str]
    isbn13: NotRequired[str]
    series: NotRequired[str]
    series_position: NotRequired[str]
    rating: NotRequired[int | None]
    date_added: NotRequired[dt.date | None]
    date_read: NotRequired[dt.date | None]
    status: NotRequired[ReadingStatus]


class BookFieldsData(TypedDict, total=False):
    """The fields of a book that a classification may propose; empty is unknown."""

    title: str
    authors: list[str]
    isbn10: str
    isbn13: str
    series: str
    series_position: str


type BookField = Literal[
    "title", "authors", "isbn10", "isbn13", "series", "series_position"
]
# The keys of `BookFieldsData`, typed so a loop over them may index it.
BOOK_FIELDS: tuple[BookField, ...] = (
    "title",
    "authors",
    "isbn10",
    "isbn13",
    "series",
    "series_position",
)


class ProposalOutcome(StrEnum):
    FILLED = "filled"
    WAITING = "waiting"
    ALREADY_WAITING = "already_waiting"
    NOTHING_NEW = "nothing_new"


class ClassifyOutcome(StrEnum):
    """What a classification of a book from its files came to."""

    WAITING = "waiting"
    ALREADY_WAITING = "already_waiting"
    NOTHING_NEW = "nothing_new"
    NO_FILE = "no_file"
    NO_TEXT = "no_text"


class FileScanError(Exception):
    """The directory cannot be scanned for book files."""


@dataclass(frozen=True, slots=True, kw_only=True)
class FileDTO:
    """A file as its directory describes it, without a read of its content.

    `modified` is the time of the last change, in nanoseconds since the epoch.
    """

    path: Path
    size: int
    modified: int


class BookFileMetadata(TypedDict):
    """What a book file says about itself; empty where it says nothing."""

    title: str
    authors: list[str]
    isbn10: str
    isbn13: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncSummaryDTO:
    created: int
    skipped: int
    ignored: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class BookSummaryDTO:
    """A book as a list shows it. `status` is the label of the reading status."""

    book_id: int
    title: str
    authors: tuple[str, ...]
    series: str
    series_position: str
    status: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadingDTO:
    """How the user rated the book, and when they added and read it."""

    rating: int | None
    date_added: dt.date | None
    date_read: dt.date | None


@dataclass(frozen=True, slots=True, kw_only=True)
class RawBookDTO:
    """A raw book as the page of its book shows it.

    `source` is the label of the source. `key` is the name the source has for
    the book. `path` is empty unless the raw book is a file. `title` to `status`
    are what the source says, empty where it says nothing; `status` is the label
    of the reading status.
    """

    source: str
    key: str
    path: str
    title: str
    authors: tuple[str, ...]
    isbn10: str
    isbn13: str
    series: str
    series_position: str
    status: str
    reading: ReadingDTO


@dataclass(frozen=True, slots=True, kw_only=True)
class BookDTO:
    """A book as its page shows it; empty where the book holds nothing."""

    summary: BookSummaryDTO
    description: str
    # The address of the cover image.
    cover_url: str
    open_library_work: str
    reading: ReadingDTO
    raw_books: tuple[RawBookDTO, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class LibraryBookDTO:
    """A book as a paid model reads it: nothing else of the book leaves the machine."""

    book_id: int
    title: str
    authors: tuple[str, ...]
    description: str


class StepData(TypedDict):
    """One book a model puts on the path of a goal, and why in one line."""

    book_id: int
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class StepDTO:
    """A book on the path of a goal; `reason` is empty for a book the user added."""

    book: BookSummaryDTO
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class GoalDTO:
    """A goal and its path: the books that serve it, in reading order."""

    goal_id: int
    text: str
    steps: tuple[StepDTO, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class GoalSummaryDTO:
    """A goal as the list of goals shows it; `books` counts the books on its path."""

    goal_id: int
    text: str
    books: int


# The numbers of books a page of the book list may show; the first is the default.
PAGE_SIZES = (10, 25, 50, 100)


@dataclass(frozen=True, slots=True, kw_only=True)
class BookListDTO:
    """One page of the books a search found. `total` counts every book found."""

    query: str
    size: int
    books: tuple[BookSummaryDTO, ...]
    total: int
    page: int
    pages: int


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncProgressDTO:
    """How far one sync is: it reached `done` of the `total` books."""

    sync: SyncType
    done: int
    total: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeDTO:
    """One proposed field: what the book holds and what is proposed for it.

    Both values are a text, or the names of the authors.
    """

    name: BookField
    held: str | tuple[str, ...]
    proposed: str | tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class DecisionDTO:
    """A book and the decision that waits for it; no change if none waits."""

    book_id: int
    title: str
    authors: tuple[str, ...]
    changes: tuple[ChangeDTO, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class CoverDTO:
    """A cover image at Open Library. `url` is the address of its medium size."""

    cover_id: int
    url: str


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkDTO:
    """A work at Open Library: one for all its editions. `work_id` is like OL45804W."""

    work_id: str
    title: str
    authors: tuple[str, ...]
    first_year: int | None
    cover: CoverDTO | None
    edition_count: int
    description: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PickerDTO:
    """A book as the library holds it, and how to find its works.

    `query` is the text the user sees and changes; `searches` are what Open
    Library gets, in order.
    """

    book_id: int
    title: str
    authors: tuple[str, ...]
    query: str
    searches: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class FoundWorksDTO:
    """The works some searches found.

    `failure` says why a search failed; `works` then holds what was found before.
    """

    works: tuple[WorkDTO, ...]
    failure: str = ""


class PickedWorkData(TypedDict):
    """What the picked work gives its book beside `BookFieldsData`; empty is none."""

    work_id: str
    description: str
    cover: bytes | None


class OpenLibraryProtocol(Protocol):
    """Every method raises `OpenLibraryError` when Open Library cannot be read."""

    def search(self, query: str) -> list[WorkDTO]:
        """Return the first works Open Library finds for `query`, best first."""

    def cover(self, cover_id: int) -> bytes:
        """Return the cover image, a JPEG."""


class LocalModelProtocol(Protocol):
    def details(self, pages: str) -> BookFieldsData:
        """Return the title and the authors that the pages of a book name.

        `LocalModelError` if the model gives no answer or one that cannot be
        read.
        """


class PaidModelProtocol(Protocol):
    def path(self, goal: str, books: list[LibraryBookDTO]) -> list[StepData]:
        """Return the books of `books` that serve the goal, in reading order.

        The model may name a book twice, or one that is not among `books`.
        `PaidModelError` if the model gives no answer or one that cannot be
        read.
        """


class WebFilesProtocol(Protocol):
    def read(self, host: str, path: str) -> bytes:
        """Return the file at `path` of `host`, asked over HTTPS.

        `DownloadError` if it cannot be read.
        """


class TransactionProtocol(Protocol):
    def atomic(self) -> AbstractContextManager[None]:
        """Keep every write made inside the block, or none of them."""


class GoodreadsExportProtocol(Protocol):
    def read(self, path: Path) -> list[RawBookData]:
        """Every book in the export at `path`; `GoodreadsExportError` if unreadable."""


class BookRepositoryProtocol(Protocol):
    def count(self) -> int: ...

    def search(
        self,
        query: str,
        *,
        done: tuple[SyncType, ...] = (),
        todo: tuple[SyncType, ...] = (),
    ) -> list[BookSummaryDTO]:
        """Return the books whose title, series or an author holds `query`.

        An empty query finds every book. The books are in title order. A found
        book has an entry in the sync log for each of `done` and for none of
        `todo`.
        """

    def get(self, book_id: int) -> BookDTO:
        """Return the book; `NotFoundError` if the library has no such book."""

    def create(self, books: list[RawBookData]) -> list[int]:
        """Add each of `books` as a raw book with a book of its own, or add none.

        Return the ids of the books made, in the order of `books`.
        """

    def fields(self, book_id: int) -> BookFieldsData:
        """Return every proposable field of the book; empty where it holds none.

        `NotFoundError` if the library has no such book.
        """

    def fill(self, book_id: int, values: BookFieldsData) -> None:
        """Write `values` to the book."""

    def set_work(self, book_id: int, work: PickedWorkData) -> None:
        """Write the picked work to the book; an empty value changes nothing.

        `NotFoundError` if the library has no such book.
        """

    def fill_empty(self, book_id: int, values: BookFieldsData) -> bool:
        """Write `values` to the book, or write none; say if they were written.

        None is written when the book holds one of their fields, or a decision
        waits for it.
        """

    def catalog(self) -> list[LibraryBookDTO]:
        """Return every book of the library, in the same order on every call."""

    def merge(self, book_id: int, other_ids: Collection[int]) -> None:
        """Move what the other books hold to the book and remove them, or do none.

        The raw books and the sync log entries move. So does the place of
        another book on the path of a goal, unless the book has one on that
        path. A decision that waits for one of the other books goes with it,
        and so does its cover image.
        `book_id` among `other_ids` is ignored. `NotFoundError` if the library
        lacks one of the books.
        """


class GoalRepositoryProtocol(Protocol):
    def summaries(self) -> list[GoalSummaryDTO]:
        """Return every goal, the oldest first."""

    def create(self, text: str) -> int:
        """Add a goal with an empty path; return its id."""

    def get(self, goal_id: int) -> GoalDTO:
        """Return the goal with its path; `NotFoundError` if no such goal."""

    def dropped(self, goal_id: int) -> set[int]:
        """Return the books the user took off the path of the goal."""

    def arrange(
        self, goal_id: int, order: list[int], *, reasons: dict[int, str]
    ) -> None:
        """Make `order` the order of the books on the path of the goal.

        A book new to the path gets its reason from `reasons`, or none. A book
        that was on the path before, also one the user took off, keeps the
        reason it has. Every book of `order` is on the path afterwards: a book
        the user took off is put back. `NotFoundError` if the library lacks the
        goal or one of the books.
        """

    def drop(self, goal_id: int, book_id: int) -> None:
        """Take the book off the path of the goal, and remember that it was on it.

        `NotFoundError` if the book is not on the path.
        """


class RawBookRepositoryProtocol(Protocol):
    def keys(self, source: BookSource) -> set[str]:
        """Return the key of every raw book that `source` gave."""

    def files(self, book_id: int) -> list[Path]:
        """Return the path of every file of the book, in path order."""


class SyncRepositoryProtocol(Protocol):
    """The sync log."""

    def counts(self) -> dict[SyncType, int]:
        """Count, for each sync with an entry, the books it reached."""

    def record(self, book_ids: Collection[int], sync: SyncType) -> None:
        """Add to the sync log that `sync` gave values to each book now."""


class DecisionRepositoryProtocol(Protocol):
    def exists(self, book_id: int) -> bool:
        """Say if a decision waits for the book."""

    def create(self, book_id: int, proposed: BookFieldsData) -> bool:
        """Store `proposed` as the decision that waits for the book.

        False, and nothing stored, if a decision waits for the book already.
        """

    def get(self, book_id: int) -> BookFieldsData | None:
        """Return what the decision that waits for the book proposes, if one waits."""

    def delete(self, book_id: int) -> None:
        """Remove the decision that waits for the book."""

    def drop_fields(self, book_id: int, names: Collection[str]) -> None:
        """Take the named fields out of the decision that waits for the book.

        A decision with no field left is removed. Nothing changes if none waits.
        """


class BookFileRepositoryProtocol(Protocol):
    def file_paths(self) -> dict[str, Path]:
        """Map content hash to path for every raw book that is a file."""

    def move_file(self, content_hash: str, path: Path) -> None:
        """Point the raw book of the file with this content at `path`."""

    def rekey_file(self, content_hash: str, new_hash: str) -> None:
        """Give the raw book of the file with this content the hash `new_hash`."""

    def fingerprints(self) -> dict[FileDTO, str]:
        """Map every file a scan has read, as it was then, to its content hash."""

    def remember(self, fingerprints: dict[FileDTO, str]) -> None:
        """Store the content hash of each file; a path stored before is replaced."""


class IgnoredExtensionsProtocol(Protocol):
    def extensions(self) -> set[str]:
        """Return the extensions the user ignores: lowercase, without the dot."""


class DiskBookFilesProtocol(Protocol):
    def find(self, directory: Path) -> list[FileDTO]:
        """Return every file under `directory` in path order; none is opened.

        The paths are absolute. A file deleted during the walk is left out.
        `FileScanError` if it is not a directory, or if a file in it cannot be
        looked at.
        """

    def fingerprint(self, path: Path) -> str:
        """Return the SHA-256 of the content in hex: a read of the whole file.

        `FileScanError` if the file cannot be opened or read.
        """

    def read(self, path: Path) -> BookFileMetadata:
        """Read the metadata embedded in an EPUB or PDF; never its pages.

        A damaged file, or one of another format, gives empty metadata.
        `FileScanError` if the file cannot be opened or read.
        """

    def pages(self, path: Path) -> str:
        """Return the text of the first and the last pages of an EPUB or PDF.

        Empty for a file that gives no text: one of page images, a damaged or
        missing one, or one of another format.
        """

    def exists(self, path: Path) -> bool: ...


class LibraryServiceProtocol(Protocol):
    def books(self, asked: BookListQuery) -> BookListDTO:
        """Return the asked page of the books the query and the filters find.

        The first page is 1. `NotFoundError` if the search has no such page, or
        the size is not one of `PAGE_SIZES`.
        """

    def book(self, book_id: int) -> BookDTO:
        """Return the book; `NotFoundError` if the library has no such book."""

    def sync_progress(self) -> tuple[SyncProgressDTO, ...]:
        """Return how far each sync is, over the whole library."""

    def import_goodreads(self, path: Path) -> SyncSummaryDTO:
        """Add the books of the export at `path` that the library does not hold."""

    def merge(self, book_id: int, other_ids: Collection[int]) -> None:
        """Merge the other books into the book, which keeps all its own values.

        The raw books and the sync log entries of the other books move to the
        book, and the other books are removed. `book_id` among `other_ids` is
        ignored. `NotFoundError` if the library lacks one of the books.
        """


class BookFilesServiceProtocol(Protocol):
    def scan(self, directory: Path) -> SyncSummaryDTO:
        """Add each file under `directory` that is not stored, as a book.

        Only a file that is new, or whose size or modification time changed
        since a scan read it, is read. A file with an ignored extension that no
        scan has read is not read and is counted in `ignored`. Of files with
        equal content, the first path in sort order counts.

        A stored file found at a new path gets the new path when its old path
        is gone or holds other content. A stored file whose content changed in
        place stays one raw book, under the new content hash. `skipped` counts
        every content that was already stored, moved and changed ones included.
        """


class ClassificationServiceProtocol(Protocol):
    def propose(self, book_id: int, proposal: BookFieldsData) -> ProposalOutcome:
        """Fill the book from `proposal`, or hold the proposal as a decision.

        Only values that differ from the book count. They are filled when the
        book holds none of their fields; otherwise nothing is filled and they
        wait as a decision. A book with a waiting decision is left alone.
        """

    def decision(self, book_id: int) -> DecisionDTO:
        """Return the book with the decision that waits for it, if one waits.

        `NotFoundError` if the library has no such book.
        """

    def classify(self, book_id: int) -> ClassifyOutcome:
        """Hold what a local model reads in the book's file as a decision.

        The model reads the pages of the first file that gives text and proposes
        the title and the authors; an ISBN comes from the text itself. Values
        that differ from the book always wait as a decision, also where the
        book holds none of them. A book with a waiting decision is left alone
        and the model is not asked. The sync log gets an entry once the model
        answered, or no file gave text.

        `NotFoundError` if the library has no such book; `LocalModelError` if
        the model cannot be read.
        """

    def decide(self, book_id: int, accepted: Collection[str]) -> None:
        """Write the accepted fields of the waiting decision to the book.

        The decision is gone after it, with the fields that were not accepted.
        `NotFoundError` if no decision waits for the book.
        """


class WorkServiceProtocol(Protocol):
    def picker(self, book_id: int, query: str | None = None) -> PickerDTO:
        """Return the book and the searches for the works it may be.

        Nothing is sent to Open Library. Without `query` the search is for the
        title and authors of the book, after a search for an ISBN the book
        holds. `NotFoundError` if the library has no such book.
        """

    def find(self, searches: Iterable[str]) -> FoundWorksDTO:
        """Search Open Library; a work two searches find stays in its first place.

        A blank search is not sent. A failed search raises nothing: the answer
        holds its message in `failure` and the works found before it.
        """

    def pick(self, book_id: int, work_id: str) -> None:
        """Give the book the title, authors, description and cover of the work.

        The sync log gets an entry for the book.

        `NotFoundError` if the library has no such book or Open Library no such
        work; `OpenLibraryError` if the work cannot be read.
        """


class GoalServiceProtocol(Protocol):
    def goals(self) -> tuple[GoalSummaryDTO, ...]:
        """Return every goal, the oldest first."""

    def goal(self, goal_id: int) -> GoalDTO:
        """Return the goal with its path; `NotFoundError` if no such goal."""

    def create(self, text: str) -> int:
        """Add the goal the user wrote, with an empty path; return its id."""

    def build(self, goal_id: int) -> int:
        """Let the paid model add books of the library to the path of the goal.

        The model reads the title, the authors and the description of every
        book, whatever its reading status. A run only adds: no book on the path
        moves, leaves or gets a new reason, and a book the user took off stays
        off. A new book goes after the book the model put before it. Return the
        number of books added.

        `NotFoundError` if no such goal; `PaidModelError` if the model cannot
        be read.
        """

    def add(self, goal_id: int, book_id: int) -> None:
        """Put the book at the end of the path; one on the path stays in place.

        `NotFoundError` if the library lacks the goal or the book.
        """

    def remove(self, goal_id: int, book_id: int) -> None:
        """Take the book off the path; no run of the model adds it again.

        `NotFoundError` if the book is not on the path of the goal.
        """

    def move(self, goal_id: int, book_id: int, *, position: int) -> None:
        """Move the book to `position` on the path; the first position is 0.

        A position past the end is the end. `NotFoundError` if the book is not
        on the path of the goal.
        """


class VendorServiceProtocol(Protocol):
    def download(self, url: str) -> bytes:
        """Return the file at `url`.

        `DownloadError` if `url` is not an HTTPS address or the file cannot be read.
        """


class ServicesProtocol(Protocol):
    """The namespace gates reach services through."""

    @property
    def library(self) -> LibraryServiceProtocol: ...

    @property
    def book_files(self) -> BookFilesServiceProtocol: ...

    @property
    def classification(self) -> ClassificationServiceProtocol: ...

    @property
    def works(self) -> WorkServiceProtocol: ...

    @property
    def goals(self) -> GoalServiceProtocol: ...

    @property
    def vendor(self) -> VendorServiceProtocol: ...


class RootRequestProtocol(Protocol):
    """The slice of the framework request the middleware touches."""

    services: ServicesProtocol
