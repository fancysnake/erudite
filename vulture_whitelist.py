"""Names in use where vulture does not look. `lint:vulture` reads this file too."""

from erudite.links.db.django.models import Sync
from erudite.pacts import BookDTO, BookListDTO, RawBookDTO, WorkDTO

# Read by the book page template.
_ = BookDTO.cover_url
# Read by the merge page template.
_ = BookDTO.reading
# Read by the template of the raw books.
_ = RawBookDTO.details
# Read by the book list template.
_ = BookListDTO.total
# Read by the template of the works found.
_ = WorkDTO.edition_count
_ = WorkDTO.first_year
# Written and filtered by keyword only.
_ = Sync.sync_type
