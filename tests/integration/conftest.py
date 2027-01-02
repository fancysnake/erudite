import csv

import pytest

from erudite import inits
from erudite.links.local_model import ollama
from erudite.links.web import https
from erudite.links.web.open_library import OpenLibraryHttp
from tests.goodreads import GOODREADS_COLUMNS
from tests.local_model import FakeOllama
from tests.open_library import FakeOpenLibrary
from tests.paid_model import FakeClaude


@pytest.fixture(name="goodreads_export")
def goodreads_export_fixture(tmp_path):
    """Return a function that writes its rows as an export and returns the path."""

    def write(*rows, columns=GOODREADS_COLUMNS):
        path = tmp_path / "goodreads_library_export.csv"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, columns, restval="", extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        return path

    return write


@pytest.fixture(name="media")
def media_fixture(settings, tmp_path):
    """Keep the cover images a test writes out of the working directory."""
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture(name="open_library")
def open_library_fixture(monkeypatch):
    """Answer for Open Library, without the wait between two requests."""
    fake = FakeOpenLibrary()
    monkeypatch.setattr(https, "urlopen", fake)
    monkeypatch.setattr(inits, "OPEN_LIBRARY", OpenLibraryHttp(interval=0))
    return fake


@pytest.fixture(name="local_model")
def local_model_fixture(monkeypatch):
    """Answer for the model that Ollama runs."""
    fake = FakeOllama()
    monkeypatch.setattr(ollama, "urlopen", fake)
    return fake


@pytest.fixture(name="paid_model")
def paid_model_fixture(monkeypatch):
    """Answer for the Claude API; the client reads where it is from the environment."""
    fake = FakeClaude()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", fake.url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-test-key")
    yield fake
    fake.close()
