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
erudite write there. The profile blocks every host except Open Library,
archive.org and the Claude API.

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

## Set up the local model

The features that read your files with a model use
[Ollama](https://ollama.com/), which runs the model on your machine. The text
of your files never leaves it. Install Ollama on the machine that holds the
files:

```sh
curl -fsSL https://ollama.com/install.sh | sh
```

On Linux the installer starts Ollama as a service at `127.0.0.1:11434`. Check
that it answers:

```sh
curl http://127.0.0.1:11434/api/version
```

Ollama uses a graphics card if the machine has one and the processor if not;
on the processor each file takes longer.

Download the model the app asks, about 3 GB:

```sh
ollama pull gemma3:4b
```

To use another model, or an Ollama on another port, set `OLLAMA_MODEL` and
`OLLAMA_HOST` (default `127.0.0.1:11434`) in the environment of the app. The
page text goes to that address, so keep it on this machine.

## Classify a book from its file

A scanned file that carries no metadata gives a book only its file name as a
title. On the home page, select such books and choose "Classify the selected
books from their files"; the page of a book has the same link for one book.

The local model reads the first and the last pages of the file and proposes a
title and authors. An ISBN comes from the page text itself, not from the model.
The proposal shows beside what the book holds. Tick the fields to accept; the
book keeps the rest. Nothing is written before you accept, and the selected
books come one after another.

A file of page images holds no text, and the page says so. A proposal you leave
without a decision waits, and the page shows it again. The admin only lists it.

## Find a book on Open Library

On the home page, select books and choose "Find the selected books on Open
Library"; the page of a book has the same link for one book. The page searches
Open Library with the title and authors of the book, and you can change the
search text. Pick a work: the book gets its title, authors, description and
cover. Nothing is saved before you pick, and an ISBN is never written. The
selected books come one after another, each with a skip.

## Merge duplicate books

On the home page, select the books that are one book and choose "Merge the
selected books". The page shows them side by side; choose "Keep this book" on
one. That book keeps its own values and gets the files and the Goodreads
entries of the others. The other books are removed, and a later import or scan
does not add them again. A merge cannot be undone.

## Build a reading path for a goal

Choose "Goals" at the top of a page and write a goal in a sentence, for example
"Become a software architect". On the page of the goal, "Ask Claude for books"
sends the goal and the title, authors and description of every book to the
Claude API. Claude selects the books that serve the goal, orders them and gives
a reason for each. Nothing else of a book leaves the machine. The answer can
take minutes, and Anthropic bills each request.

Move a book up or down, remove it, or search the library and add one. A later
run only adds books: it keeps your order and leaves a removed book off the
path.

The app connects to Claude with the sign-in of the
[`ant` CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart).
Run `ant auth login` once and sign in to the Claude Console in the browser.
Anthropic bills the Console organization, not a claude.ai plan. If the
environment sets `ANTHROPIC_API_KEY`, the app uses that key instead. Set a key
outside the repository, never in a file under `env/`. To use another model than
`claude-opus-5-5`, set `CLAUDE_MODEL`.

## See what each book has been through

A sync log records each Goodreads import, file scan, Open Library pick and
classification of a book. On the home page, the "With" and "Without" filters
show the books that have or lack a step, and each step shows how many books
reached it.

## Work on it

```sh
mise tasks          # every task, with a description
mise run check      # format and lint
mise run test:py    # all tests
mise run fullcheck  # the gate before a commit
```

`mise run bootstrap` installs the commit hooks. They run through
[hk](https://hk.jdx.dev/) and are configured in `hk.pkl`.
