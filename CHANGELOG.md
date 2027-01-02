# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog],
and this project adheres to [Semantic Versioning].

## [Unreleased]

### Added

- "Goals" lists the goals the user wrote. On the page of a goal, "Ask Claude
  for books" lets the Claude API select the books of the library that serve the
  goal, order them and give a reason for each. The user moves, removes and adds
  books; a later run only adds books and leaves a removed book off the path.
  The credentials come from `ant auth login`, the model from `CLAUDE_MODEL`.
- A merge moves the place of a merged book on the path of a goal to the kept
  book.

## [0.2.0] - 2026-12-27

### Added

- The home page lists the books, with a search by title, author or series, and
  10, 25, 50 or 100 books per page.
- A book has its own page with its cover, authors, series, reading status,
  description, Open Library work, files and Goodreads entries.
- `mise run dj import_goodreads <export.csv>` adds the books of a Goodreads
  library export; a second import leaves books already in the library unchanged.
- `mise run dj scan_files <directory>` adds every file under a directory as a
  book, with the metadata an EPUB or PDF carries. A second scan reads only the
  new and the changed files and adds nothing. No file is written to.
- The scan leaves out a file whose extension is on the list of ignored file
  extensions, and its summary counts those files.
- The import and the scan keep what they found as a read-only raw book next to
  the book. A book deleted from the library is not added again.
- "Find on Open Library" on the page of a book, and for the books selected on
  the home page, searches Open Library with text the user can change. One pick
  gives the book the title, authors, description and cover of the work. Nothing
  is saved before a pick, and an ISBN is never written.
- "Classify from the file" on the page of a book, and for the books selected on
  the home page, lets a local model in Ollama read the first and the last pages
  of the book's file. It proposes a title and authors; an ISBN comes from the
  page text. The user accepts all fields, some or none. `OLLAMA_MODEL` and
  `OLLAMA_HOST` choose the model and where it runs.
- `mise run dj propose <book id> --title … --authors …` proposes details for a
  book by hand. The proposal fills the fields the book lacks; if the book holds
  one of the proposed fields, the proposal waits on the "Classify from the
  file" page.
- "Merge the selected books" on the home page shows the selected books, each
  with a "Keep this book" button. The kept book keeps its own values and gets
  the files and the Goodreads entries of the other books, which are removed. A
  later import or scan adds none of them again. A merge cannot be undone.
- A sync log records each Goodreads import, file scan, Open Library pick and
  classification of a book. The home page filters the books by the steps they
  have or lack, and counts the books each step has reached.
- The admin lists books, authors, raw books, decisions and the sync log. It
  changes the reading status of a book, and a filter finds the books that have
  no author.

### Changed

- `mise run bootstrap` also downloads the vendored files.

## [0.1.0] - 2026-11-21

### Added

- `mise run bootstrap` sets up a fresh clone: dependencies, commit hooks, database.
- `mise run start` serves the home page on <http://localhost:8020>.
- The Django admin answers at `/admin/`.

<!-- Links -->
[keep a changelog]: https://keepachangelog.com/en/1.0.0/
[semantic versioning]: https://semver.org/spec/v2.0.0.html

<!-- Versions -->
[unreleased]: https://github.com/fancysnake/erudite/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/fancysnake/erudite/releases/tag/v0.2.0
[0.1.0]: https://github.com/fancysnake/erudite/releases/tag/v0.1.0
