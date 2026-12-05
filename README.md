# erudite

A book manager that runs on your own machine. It builds one library from a
Goodreads export, a directory of e-book files and the books on your shelf,
then orders the to-read list by goal, by series and by topic.

The plan is in [issue #2](https://github.com/fancysnake/erudite/issues/2).

## Run it

You need [mise](https://mise.jdx.dev/).

```sh
mise install
mise run bootstrap
mise run start
```

Open <http://localhost:8020>. The admin is at `/admin/`; create a login with
`mise run dj createsuperuser`.

## Run it sandboxed

With [fence](https://github.com/fencesandbox/fence), the kernel stops erudite
from writing to a book file. From the repository directory, start the app or
scan your books:

```sh
fence --settings fence.erudite.example.jsonc -p 8020 -- mise run start
fence --settings fence.erudite.example.jsonc --expose-host-path ~/Books -- mise run dj scan_files ~/Books
```

`--expose-host-path` makes the book directory readable and not writable. Keep
that directory outside the repository and `/tmp`, because the profile lets
erudite write there. The profile blocks every host except Open Library and
archive.org.

## Import your Goodreads library

Export it at <https://www.goodreads.com/review/import>, then:

```sh
mise run dj import_goodreads ~/Downloads/goodreads_library_export.csv
```

The import adds the books the library does not hold yet. It never changes a
book that is already there, so you can run it again after each new export.

## Scan your e-book files

```sh
mise run dj scan_files ~/Books
```

The scan adds every file under the directory as a book. For an EPUB or PDF the
book gets the title, authors and ISBN the file carries. A file that carries no
title becomes a book named after the file, with no author; correct it in the
admin under Books, where the filter on authors finds the books that have none.
The scan only reads the files. Run it again after you add files: it skips the
ones it knows, even after you rename or move them.

To leave out files that are not books, add their extension, for example `png`,
in the admin under Ignored file extensions. The next scan does not add new
files with that extension; books it already added stay. To leave out one file,
for example a ZIP archive that holds only images, delete its book: the scan
does not add it again.

## Raw books

The import and the scan store what they found as a raw book, next to the book
you see and edit. The admin lists raw books with their source and file path.
They are read-only: your edits go to the book and the next run leaves it alone.

## Work on it

```sh
mise tasks          # every task, with a description
mise run check      # format and lint
mise run test:py    # all tests
mise run fullcheck  # the gate before a commit
```

`mise run bootstrap` installs the commit hooks. They run through
[hk](https://hk.jdx.dev/) and are configured in `hk.pkl`.
