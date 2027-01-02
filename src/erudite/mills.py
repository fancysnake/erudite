"""Business logic: services over the protocols in pacts."""

import math
import re
from typing import TYPE_CHECKING, override
from urllib.parse import urlsplit, urlunsplit

from erudite.pacts import (
    BOOK_FIELDS,
    PAGE_SIZES,
    BookFieldsData,
    BookFilesServiceProtocol,
    BookListDTO,
    BookSource,
    ChangeDTO,
    ClassificationServiceProtocol,
    ClassifyOutcome,
    DecisionDTO,
    DownloadError,
    FoundWorksDTO,
    GoalServiceProtocol,
    LibraryServiceProtocol,
    NotFoundError,
    OpenLibraryError,
    PickedWorkData,
    PickerDTO,
    ProposalOutcome,
    RawBookData,
    SyncProgressDTO,
    SyncSummaryDTO,
    SyncType,
    VendorServiceProtocol,
    WorkServiceProtocol,
)
from erudite.specs import ISBN_IN_TEXT, WORK_ID

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable
    from pathlib import Path

    from erudite.pacts import (
        BookDTO,
        BookFileRepositoryProtocol,
        BookListQuery,
        BookRepositoryProtocol,
        DecisionRepositoryProtocol,
        DiskBookFilesProtocol,
        FileDTO,
        GoalDTO,
        GoalRepositoryProtocol,
        GoalSummaryDTO,
        GoodreadsExportProtocol,
        IgnoredExtensionsProtocol,
        LocalModelProtocol,
        OpenLibraryProtocol,
        PaidModelProtocol,
        RawBookRepositoryProtocol,
        SyncRepositoryProtocol,
        TransactionProtocol,
        WebFilesProtocol,
        WorkDTO,
    )


class LibraryService(LibraryServiceProtocol):
    def __init__(
        self,
        *,
        books: BookRepositoryProtocol,
        raw_books: RawBookRepositoryProtocol,
        syncs: SyncRepositoryProtocol,
        goodreads: GoodreadsExportProtocol,
        transaction: TransactionProtocol,
    ) -> None:
        self._books = books
        self._raw_books = raw_books
        self._syncs = syncs
        self._goodreads = goodreads
        self._transaction = transaction

    @override
    def books(self, asked: BookListQuery) -> BookListDTO:
        page, size = asked["page"], asked["size"]
        if size not in PAGE_SIZES:
            msg = f"The book list has no pages of {size} books."
            raise NotFoundError(msg)
        query = asked["query"].strip()
        # shortcut: every found book is loaded to cut one page, move the cut to
        # the repository when the list gets slow.
        found = self._books.search(query, done=asked["done"], todo=asked["todo"])
        pages = max(math.ceil(len(found) / size), 1)
        if not 1 <= page <= pages:
            msg = f"The book list has no page {page}."
            raise NotFoundError(msg)
        return BookListDTO(
            query=query,
            size=size,
            books=tuple(found[(page - 1) * size : page * size]),
            total=len(found),
            page=page,
            pages=pages,
        )

    @override
    def book(self, book_id: int) -> BookDTO:
        return self._books.get(book_id)

    @override
    def sync_progress(self) -> tuple[SyncProgressDTO, ...]:
        total, counts = self._books.count(), self._syncs.counts()
        return tuple(
            SyncProgressDTO(sync=sync, done=counts.get(sync, 0), total=total)
            for sync in SyncType
        )

    @override
    def import_goodreads(self, path: Path) -> SyncSummaryDTO:
        # A book already in the library is left alone: its status and every
        # edit made in the app belong to the user.
        exported = {book["key"]: book for book in self._goodreads.read(path)}
        known = self._raw_books.keys(BookSource.GOODREADS)
        new = [book for key, book in exported.items() if key not in known]
        with self._transaction.atomic():
            created = self._books.create(new)
            self._syncs.record(created, SyncType.GOODREADS)
        return SyncSummaryDTO(created=len(new), skipped=len(exported) - len(new))

    @override
    def merge(self, book_id: int, other_ids: Collection[int]) -> None:
        self._books.merge(book_id, other_ids)


def _is_ignored(path: Path, ignored: set[str]) -> bool:
    return path.suffix.lower().removeprefix(".") in ignored


def _changes(
    known: dict[str, Path],
    *,
    seen: dict[Path, str],
    found: dict[str, Path],
    exists: Callable[[Path], bool],
) -> tuple[dict[str, str], dict[str, Path]]:
    """Decide which stored files changed in place and which moved.

    `known` maps each stored hash to its path, `seen` each path on the shelf to
    its hash, `found` each hash on the shelf to its first path. Return the old
    hash under each new one, and the new path under each moved hash.
    """
    rekeys: dict[str, str] = {}
    moves: dict[str, Path] = {}
    for content_hash, path in known.items():
        current = seen.get(path)
        if (first := found.get(content_hash)) is None:
            # Changed in place: the stored path holds content no book has.
            if current is not None and current not in known:
                # One stored file per new hash: the hash is a unique key.
                rekeys.setdefault(current, content_hash)
            continue
        replaced = current is not None and current != content_hash
        # A copy at a second path leaves the stored path alone.
        if first != path and (replaced or not exists(path)):
            moves[content_hash] = first
    return rekeys, moves


class BookFilesService(BookFilesServiceProtocol):
    def __init__(
        self,
        *,
        books: BookRepositoryProtocol,
        syncs: SyncRepositoryProtocol,
        files: BookFileRepositoryProtocol,
        ignored: IgnoredExtensionsProtocol,
        disk: DiskBookFilesProtocol,
        transaction: TransactionProtocol,
    ) -> None:
        self._books = books
        self._syncs = syncs
        self._transaction = transaction
        self._files = files
        self._ignored = ignored
        self._disk = disk

    @override
    def scan(self, directory: Path) -> SyncSummaryDTO:
        ignored = self._ignored.extensions()
        seen, unread = self._hashes(directory, ignored)
        found: dict[str, Path] = {}
        for path, content_hash in seen.items():
            found.setdefault(content_hash, path)
        known = self._files.file_paths()
        rekeys, moves = _changes(
            known, seen=seen, found=found, exists=self._disk.exists
        )
        unknown = {h: p for h, p in found.items() if h not in known and h not in rekeys}
        left_out = {h for h, p in unknown.items() if _is_ignored(p, ignored)}
        new = [self._raw_book(h, p) for h, p in unknown.items() if h not in left_out]
        with self._transaction.atomic():
            self._update_stored(rekeys, moves)
            created = self._books.create(new)
            self._syncs.record(created, SyncType.FILE)
        return SyncSummaryDTO(
            created=len(new),
            skipped=len(found) - len(unknown),
            ignored=unread + sum(h in left_out for h in seen.values()),
        )

    def _update_stored(self, rekeys: dict[str, str], moves: dict[str, Path]) -> None:
        for new_hash, old_hash in rekeys.items():
            self._files.rekey_file(old_hash, new_hash)
        for content_hash, path in moves.items():
            self._files.move_file(content_hash, path)

    def _hashes(
        self, directory: Path, ignored: set[str]
    ) -> tuple[dict[Path, str], int]:
        """Map each file under `directory` to its content hash; count the unread.

        A file is read only when no scan has read it as it is now.
        """
        fingerprints = self._files.fingerprints()
        seen: dict[Path, str] = {}
        fresh: dict[FileDTO, str] = {}
        unread = 0
        for file in self._disk.find(directory):
            if (content_hash := fingerprints.get(file)) is None:
                if _is_ignored(file.path, ignored):
                    unread += 1
                    continue
                content_hash = fresh[file] = self._disk.fingerprint(file.path)
            seen[file.path] = content_hash
        # shortcut: the fingerprint of a deleted file stays stored, prune when
        # the table grows past what one query loads fast.
        self._files.remember(fresh)
        return seen, unread

    def _raw_book(self, content_hash: str, path: Path) -> RawBookData:
        metadata = self._disk.read(path)
        isbn10, isbn13 = metadata["isbn10"], metadata["isbn13"]
        return RawBookData(
            source=BookSource.FILE,
            key=content_hash,
            title=metadata["title"] or path.stem,
            authors=metadata["authors"],
            path=path,
            # A number whose check digit is wrong is not an ISBN.
            isbn10=isbn10 if _is_isbn10(isbn10) else "",
            isbn13=isbn13 if _is_isbn13(isbn13) else "",
        )


def _new(held: BookFieldsData, proposal: BookFieldsData) -> BookFieldsData:
    """Return the values of `proposal` that differ from what the book holds."""
    new = proposal.copy()
    if "authors" in new:
        # Trimmed, each name once in first place, none empty.
        names = (name.strip() for name in new["authors"])
        new["authors"] = list({name: None for name in names if name})
    for name in BOOK_FIELDS:
        # An empty value proposes nothing; a value the book holds changes nothing.
        if name in new and (not new[name] or new[name] == held.get(name)):
            del new[name]
    return new


def _is_isbn13(digits: str) -> bool:
    return (
        digits.isdecimal()
        and digits.startswith(("978", "979"))
        and sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(digits)) % 10 == 0
    )


def _is_isbn10(digits: str) -> bool:
    values = (10 if d == "X" else int(d) for d in digits)
    return sum((10 - i) * value for i, value in enumerate(values)) % 11 == 0


def _isbns(text: str) -> BookFieldsData:
    """Return the first ISBN of each length that `text` prints.

    A number whose check digit is wrong is not an ISBN.
    """
    found = BookFieldsData()
    for match in ISBN_IN_TEXT.finditer(text):
        printed: str = match[1]
        digits = re.sub(r"[^\dX]", "", printed.upper())
        if len(digits) == len("9780552131063") and _is_isbn13(digits):
            found.setdefault("isbn13", digits)
        elif len(digits) == len("0552131067") and _is_isbn10(digits):
            found.setdefault("isbn10", digits)
    return found


def _frozen(value: str | list[str]) -> str | tuple[str, ...]:
    return tuple(value) if isinstance(value, list) else value


class ClassificationService(ClassificationServiceProtocol):
    def __init__(
        self,
        *,
        books: BookRepositoryProtocol,
        raw_books: RawBookRepositoryProtocol,
        decisions: DecisionRepositoryProtocol,
        syncs: SyncRepositoryProtocol,
        disk: DiskBookFilesProtocol,
        model: LocalModelProtocol,
        transaction: TransactionProtocol,
    ) -> None:
        self._books = books
        self._raw_books = raw_books
        self._decisions = decisions
        self._syncs = syncs
        self._disk = disk
        self._model = model
        self._transaction = transaction

    @override
    def propose(self, book_id: int, proposal: BookFieldsData) -> ProposalOutcome:
        if self._decisions.exists(book_id):
            return ProposalOutcome.ALREADY_WAITING
        if not (new := _new(self._books.fields(book_id), proposal)):
            return ProposalOutcome.NOTHING_NEW
        if self._books.fill_empty(book_id, new):
            return ProposalOutcome.FILLED
        if self._decisions.create(book_id, new):
            return ProposalOutcome.WAITING
        return ProposalOutcome.ALREADY_WAITING

    @override
    def decision(self, book_id: int) -> DecisionDTO:
        held = self._books.fields(book_id)
        proposed = self._decisions.get(book_id) or BookFieldsData()
        return DecisionDTO(
            book_id=book_id,
            title=held.get("title", ""),
            authors=tuple(held.get("authors", [])),
            changes=tuple(
                ChangeDTO(
                    name=name,
                    held=_frozen(held.get(name, "")),
                    proposed=_frozen(proposed[name]),
                )
                for name in BOOK_FIELDS
                if name in proposed
            ),
        )

    @override
    def classify(self, book_id: int) -> ClassifyOutcome:
        held = self._books.fields(book_id)
        if self._decisions.exists(book_id):
            return ClassifyOutcome.ALREADY_WAITING
        if not (paths := self._raw_books.files(book_id)):
            return ClassifyOutcome.NO_FILE
        pages = next((text for path in paths if (text := self._disk.pages(path))), "")
        if not pages:
            self._syncs.record([book_id], SyncType.CLASSIFICATION)
            return ClassifyOutcome.NO_TEXT
        # The model can invent digits: an ISBN is taken from the text only.
        new = _new(held, {**self._model.details(pages), **_isbns(pages)})
        with self._transaction.atomic():
            self._syncs.record([book_id], SyncType.CLASSIFICATION)
            if not new:
                return ClassifyOutcome.NOTHING_NEW
            # The model can be wrong: nothing is filled without the user.
            if not self._decisions.create(book_id, new):
                return ClassifyOutcome.ALREADY_WAITING
        return ClassifyOutcome.WAITING

    @override
    def decide(self, book_id: int, accepted: Collection[str]) -> None:
        with self._transaction.atomic():
            if (values := self._decisions.get(book_id)) is None:
                msg = f"No decision waits for book {book_id}."
                raise NotFoundError(msg)
            for name in BOOK_FIELDS:
                if name in values and name not in accepted:
                    del values[name]
            self._books.fill(book_id, values)
            self._decisions.delete(book_id)


def _first_visit(held: BookFieldsData) -> tuple[str, list[str]]:
    """Return the query a page shows before the user types one, and its searches.

    The searches are the ISBN, if the book holds one, then the query.
    """
    query = " ".join([held.get("title", ""), *held.get("authors", [])]).strip()
    isbn = held.get("isbn13") or held.get("isbn10")
    return query, [f"isbn:{isbn}", query] if isbn else [query]


class WorkService(WorkServiceProtocol):
    def __init__(
        self,
        *,
        books: BookRepositoryProtocol,
        syncs: SyncRepositoryProtocol,
        decisions: DecisionRepositoryProtocol,
        open_library: OpenLibraryProtocol,
        transaction: TransactionProtocol,
    ) -> None:
        self._books = books
        self._syncs = syncs
        self._decisions = decisions
        self._open_library = open_library
        self._transaction = transaction

    @override
    def picker(self, book_id: int, query: str | None = None) -> PickerDTO:
        held = self._books.fields(book_id)
        # `None` is a first visit; a blank query is one the user sent.
        if query is None:
            query, searches = _first_visit(held)
        else:
            query = query.strip()
            searches = [query]
        return PickerDTO(
            book_id=book_id,
            title=held.get("title", ""),
            authors=tuple(held.get("authors", [])),
            query=query,
            searches=tuple(searches),
        )

    @override
    def find(self, searches: Iterable[str]) -> FoundWorksDTO:
        works: dict[str, WorkDTO] = {}
        failure = ""
        for text in [text for search in searches if (text := search.strip())]:
            try:
                found = self._open_library.search(text)
            except OpenLibraryError as exc:
                failure = str(exc)
                break
            for work in found:
                works.setdefault(work.work_id, work)
        return FoundWorksDTO(works=tuple(works.values()), failure=failure)

    @override
    def pick(self, book_id: int, work_id: str) -> None:
        if not WORK_ID.fullmatch(work_id):
            msg = f"{work_id!r} is not an Open Library work id."
            raise NotFoundError(msg)
        # Fails here for a book the library lacks, before any request is sent.
        self._books.fields(book_id)
        if not (found := self._open_library.search(f"key:/works/{work_id}")):
            msg = f"Open Library has no work {work_id}."
            raise NotFoundError(msg)
        work = found[0]
        cover = self._open_library.cover(work.cover.cover_id) if work.cover else None
        picked = PickedWorkData(
            work_id=work_id, description=work.description, cover=cover
        )
        # An empty title or no author changes nothing.
        values = BookFieldsData()
        if work.title:
            values["title"] = work.title
        if work.authors:
            values["authors"] = list(work.authors)
        with self._transaction.atomic():
            self._books.set_work(book_id, picked)
            self._books.fill(book_id, values)
            # Accepting an older proposal for these values would undo the pick.
            self._decisions.drop_fields(book_id, set(values))
            self._syncs.record([book_id], SyncType.OPEN_LIBRARY)


def _placed(path: list[int], proposed: list[int]) -> list[int]:
    """Return `path` with each new book of `proposed` in its place.

    A new book goes right after the book that `proposed` has before it. The
    books of `path` keep their order.
    """
    placed = list(path)
    before: int | None = None
    for book_id in proposed:
        if book_id not in placed:
            index = 0 if before is None else placed.index(before) + 1
            placed.insert(index, book_id)
        before = book_id
    return placed


def _path(goal: GoalDTO) -> list[int]:
    return [step.book.book_id for step in goal.steps]


class GoalService(GoalServiceProtocol):
    def __init__(
        self,
        *,
        goals: GoalRepositoryProtocol,
        books: BookRepositoryProtocol,
        model: PaidModelProtocol,
        transaction: TransactionProtocol,
    ) -> None:
        self._goals = goals
        self._books = books
        self._model = model
        self._transaction = transaction

    @override
    def goals(self) -> tuple[GoalSummaryDTO, ...]:
        return tuple(self._goals.summaries())

    @override
    def goal(self, goal_id: int) -> GoalDTO:
        return self._goals.get(goal_id)

    @override
    def create(self, text: str) -> int:
        return self._goals.create(text)

    @override
    def build(self, goal_id: int) -> int:
        goal = self._goals.get(goal_id)
        # An empty library has nothing to send, and the model is paid by the call.
        if not (library := self._books.catalog()):
            return 0
        answer = self._model.path(goal.text, library)
        # The model may take minutes, and the user may change the path meanwhile:
        # read the path again, in the transaction that writes it.
        with self._transaction.atomic():
            path = _path(self._goals.get(goal_id))
            # The model can invent a number; a book the user took off stays off.
            offered = {book.book_id for book in library} - self._goals.dropped(goal_id)
            reasons: dict[int, str] = {}
            for step in answer:
                if step["book_id"] in offered:
                    # Of a book named twice, the first place counts.
                    reasons.setdefault(step["book_id"], step["reason"].strip())
            new = {b: reason for b, reason in reasons.items() if b not in path}
            self._goals.arrange(goal_id, _placed(path, list(reasons)), reasons=new)
        return len(new)

    @override
    def add(self, goal_id: int, book_id: int) -> None:
        path = _path(self._goals.get(goal_id))
        if book_id not in path:
            self._goals.arrange(goal_id, [*path, book_id], reasons={})

    @override
    def remove(self, goal_id: int, book_id: int) -> None:
        self._goals.drop(goal_id, book_id)

    @override
    def move(self, goal_id: int, book_id: int, *, position: int) -> None:
        path = _path(self._goals.get(goal_id))
        if book_id not in path:
            msg = f"Book {book_id} is not on the path of goal {goal_id}."
            raise NotFoundError(msg)
        path.remove(book_id)
        path.insert(position, book_id)
        self._goals.arrange(goal_id, path, reasons={})


class VendorService(VendorServiceProtocol):
    def __init__(self, *, web: WebFilesProtocol) -> None:
        self._web = web

    @override
    def download(self, url: str) -> bytes:
        address = urlsplit(url)
        if address.scheme != "https":
            msg = f"{url} is not an HTTPS address."
            raise DownloadError(msg)
        path = urlunsplit(("", "", address.path, address.query, ""))
        return self._web.read(address.netloc, path)
