from pathlib import Path
from unittest.mock import MagicMock

import pytest

from erudite.mills import BookFilesService
from erudite.pacts import BookSource, FileDTO, SyncSummaryDTO, SyncType
from tests.transactions import inside_transaction

SHELF = Path("/books")
MORT_FILE = SHELF / "mort.epub"
DUNE_FILE = SHELF / "scan_0042.pdf"
MORT_METADATA = {
    "title": "Mort",
    "authors": ["Terry Pratchett"],
    "isbn10": "0552131067",
    "isbn13": "9780552131063",
}
NO_METADATA = {"title": "", "authors": [], "isbn10": "", "isbn13": ""}
MORT_BOOK = {
    "source": BookSource.FILE,
    "key": "aa",
    "title": "Mort",
    "authors": ["Terry Pratchett"],
    "path": MORT_FILE,
    "isbn10": "0552131067",
    "isbn13": "9780552131063",
}


def _file(path, *, size=1, modified=1):
    return FileDTO(path=path, size=size, modified=modified)


def _scanner(
    *, on_disk, known=None, read_before=(), ignored=(), elsewhere=(), metadata=None
):
    """Return the service and its mocks: books, files, disk.

    `on_disk` maps each path under the shelf to its content hash, `known` each
    stored content hash to its path. `read_before` are the files a scan has read
    as they are now, `elsewhere` the paths that exist outside the shelf.
    """
    books, files, disk = MagicMock(), MagicMock(), MagicMock()
    files.file_paths.return_value = known or {}
    files.fingerprints.return_value = {
        file: on_disk.get(file.path, "gone") for file in read_before
    }
    ignored_extensions = MagicMock()
    ignored_extensions.extensions.return_value = set(ignored)
    disk.find.return_value = [_file(path) for path in on_disk]
    disk.fingerprint.side_effect = on_disk.__getitem__
    disk.read.side_effect = lambda path: (
        (metadata or MORT_METADATA) if path == MORT_FILE else NO_METADATA
    )
    disk.exists.side_effect = lambda path: path in {*on_disk, *elsewhere}
    service = BookFilesService(
        books=books,
        syncs=books.syncs,
        files=files,
        ignored=ignored_extensions,
        disk=disk,
        transaction=books.transaction,
    )
    return service, books, files, disk


def test_a_first_scan_adds_every_file_as_a_raw_book_with_its_metadata():
    service, books, files, disk = _scanner(on_disk={MORT_FILE: "aa"})

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=1, skipped=0)
    disk.find.assert_called_once_with(SHELF)
    books.create.assert_called_once_with([MORT_BOOK])
    files.remember.assert_called_once_with({_file(MORT_FILE): "aa"})
    files.move_file.assert_not_called()
    files.rekey_file.assert_not_called()


def test_a_scan_logs_a_sync_for_each_new_book_in_the_transaction_that_adds_it():
    service, books, _files, _disk = _scanner(on_disk={MORT_FILE: "aa"})
    books.create.return_value = [7]

    service.scan(SHELF)

    assert inside_transaction(books) == ["create", "syncs.record"]
    books.syncs.record.assert_called_once_with([7], SyncType.FILE)


def test_a_scan_saves_moved_and_changed_files_in_the_transaction_that_adds_books():
    old = SHELF / "unsorted" / "mort.epub"
    service, books, files, _ = _scanner(
        on_disk={MORT_FILE: "aa", DUNE_FILE: "cc"}, known={"aa": old, "bb": DUNE_FILE}
    )
    books.attach_mock(files, "files")

    service.scan(SHELF)

    calls = inside_transaction(books)

    assert sorted(calls[:2]) == ["files.move_file", "files.rekey_file"]
    assert calls[2:] == ["create", "syncs.record"]


@pytest.mark.parametrize("path", (DUNE_FILE, SHELF / "Cover.PDF"))
def test_a_new_file_with_an_ignored_extension_is_left_out_and_not_read(path):
    service, books, files, disk = _scanner(
        on_disk={MORT_FILE: "aa", path: "bb"}, ignored=["pdf"]
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=1, skipped=0, ignored=1)
    books.create.assert_called_once_with([MORT_BOOK])
    disk.fingerprint.assert_called_once_with(MORT_FILE)
    disk.read.assert_called_once_with(MORT_FILE)
    files.remember.assert_called_once_with({_file(MORT_FILE): "aa"})


def test_a_stored_file_stays_when_its_extension_becomes_ignored():
    service, books, files, disk = _scanner(
        on_disk={MORT_FILE: "aa"},
        known={"aa": MORT_FILE},
        read_before=[_file(MORT_FILE)],
        ignored=["epub"],
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=0, skipped=1)
    books.create.assert_called_once_with([])
    disk.fingerprint.assert_not_called()
    files.move_file.assert_not_called()


def test_a_file_read_before_but_not_stored_is_left_out_once_ignored():
    service, books, _, disk = _scanner(
        on_disk={DUNE_FILE: "bb"}, read_before=[_file(DUNE_FILE)], ignored=["pdf"]
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=0, skipped=0, ignored=1)
    books.create.assert_called_once_with([])
    disk.read.assert_not_called()


def test_every_ignored_copy_counts_whether_or_not_a_scan_read_it():
    read, copy, unread = (SHELF / name for name in ("a.pdf", "b.pdf", "c.pdf"))
    service, _, _, _ = _scanner(
        on_disk={read: "bb", copy: "bb", unread: "bb"},
        read_before=[_file(read), _file(copy)],
        ignored=["pdf"],
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=0, skipped=0, ignored=3)


def test_a_file_that_gives_no_title_takes_its_file_name():
    service, books, _, _ = _scanner(on_disk={DUNE_FILE: "bb"})

    service.scan(SHELF)

    books.create.assert_called_once_with(
        [
            {
                "source": BookSource.FILE,
                "key": "bb",
                "title": "scan_0042",
                "authors": [],
                "path": DUNE_FILE,
                "isbn10": "",
                "isbn13": "",
            }
        ]
    )


def test_an_unchanged_known_file_is_skipped_and_not_read_again():
    service, _, files, disk = _scanner(
        on_disk={MORT_FILE: "aa", DUNE_FILE: "bb"},
        known={"aa": MORT_FILE},
        read_before=[_file(MORT_FILE)],
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=1, skipped=1)
    disk.fingerprint.assert_called_once_with(DUNE_FILE)
    disk.read.assert_called_once_with(DUNE_FILE)
    files.remember.assert_called_once_with({_file(DUNE_FILE): "bb"})
    disk.exists.assert_not_called()
    files.move_file.assert_not_called()


@pytest.mark.parametrize(
    "read_before",
    ([], [_file(MORT_FILE, size=2)], [_file(MORT_FILE, modified=2)]),
    ids=("never read", "other size", "other time"),
)
def test_a_known_file_is_read_again_unless_a_scan_read_it_as_it_is(read_before):
    service, books, files, disk = _scanner(
        on_disk={MORT_FILE: "aa"}, known={"aa": MORT_FILE}, read_before=read_before
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=0, skipped=1)
    disk.fingerprint.assert_called_once_with(MORT_FILE)
    files.remember.assert_called_once_with({_file(MORT_FILE): "aa"})
    disk.read.assert_not_called()
    books.create.assert_called_once_with([])


def test_a_known_file_that_moved_gets_its_new_path():
    old = SHELF / "unsorted" / "mort.epub"
    service, books, files, _ = _scanner(on_disk={MORT_FILE: "aa"}, known={"aa": old})

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=0, skipped=1)
    files.move_file.assert_called_once_with("aa", MORT_FILE)
    books.create.assert_called_once_with([])


def test_a_copy_of_a_known_file_leaves_the_stored_path_alone():
    old = Path("/elsewhere/mort.epub")
    service, _, files, disk = _scanner(
        on_disk={MORT_FILE: "aa"}, known={"aa": old}, elsewhere=[old]
    )

    service.scan(SHELF)

    disk.exists.assert_called_once_with(old)
    files.move_file.assert_not_called()


def test_of_two_copies_on_the_shelf_the_stored_path_stays_and_one_book_exists():
    copy = SHELF / "a-copy.epub"
    service, books, files, _ = _scanner(
        on_disk={copy: "aa", MORT_FILE: "aa"}, known={"aa": MORT_FILE}
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=0, skipped=1)
    files.remember.assert_called_once_with({_file(copy): "aa", _file(MORT_FILE): "aa"})
    files.move_file.assert_not_called()
    books.create.assert_called_once_with([])


def test_a_stored_file_whose_content_changed_in_place_stays_one_raw_book():
    service, books, files, disk = _scanner(
        on_disk={MORT_FILE: "cc"}, known={"aa": MORT_FILE}
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=0, skipped=1)
    files.rekey_file.assert_called_once_with("aa", "cc")
    books.create.assert_called_once_with([])
    disk.read.assert_not_called()
    files.move_file.assert_not_called()


def test_a_stored_path_that_holds_other_content_gives_way_to_the_moved_file():
    moved = SHELF / "sorted" / "mort.epub"
    service, books, files, _ = _scanner(
        on_disk={DUNE_FILE: "bb", moved: "aa"}, known={"aa": DUNE_FILE}
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=1, skipped=1)
    files.move_file.assert_called_once_with("aa", moved)
    files.rekey_file.assert_not_called()
    assert [book["key"] for book in books.create.call_args.args[0]] == ["bb"]


def test_two_stored_files_changed_to_equal_content_give_one_the_new_hash():
    service, books, files, _ = _scanner(
        on_disk={MORT_FILE: "cc", DUNE_FILE: "cc"},
        known={"aa": MORT_FILE, "bb": DUNE_FILE},
    )

    summary = service.scan(SHELF)

    assert summary == SyncSummaryDTO(created=0, skipped=1)
    files.rekey_file.assert_called_once_with("aa", "cc")
    files.move_file.assert_not_called()
    books.create.assert_called_once_with([])


def test_a_file_isbn_whose_check_digit_is_wrong_is_left_out():
    metadata = {**MORT_METADATA, "isbn10": "0552131068", "isbn13": "9780552131064"}
    service, books, _, _ = _scanner(on_disk={MORT_FILE: "aa"}, metadata=metadata)

    service.scan(SHELF)

    books.create.assert_called_once_with([{**MORT_BOOK, "isbn10": "", "isbn13": ""}])
