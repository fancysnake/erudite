"""Business invariants: pure constants, read by mills only."""

import re

# An Open Library work id, like OL45804W. It goes into request paths and searches.
WORK_ID = re.compile(r"OL\d+W")

# An ISBN as a page prints it, like `ISBN-13: 978-0-552-13106-3`. The digits
# may be parted by hyphens, also the ones a typesetter uses.
ISBN_IN_TEXT = re.compile(
    r"ISBN(?:-1[03])?[:\s]*(\d[\d\-\u2010-\u2013]{8,15}[\dX])", re.IGNORECASE
)
