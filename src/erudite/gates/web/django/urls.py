from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path

from erudite.gates.web.django.book import book
from erudite.gates.web.django.classify import classify, classify_queue, classify_read
from erudite.gates.web.django.home import home
from erudite.gates.web.django.merge import merge
from erudite.gates.web.django.open_library import (
    open_library,
    open_library_queue,
    open_library_works,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", home, name="home"),
    path("books/<int:book_id>/", book, name="book"),
    path("books/open-library/", open_library_queue, name="open_library_queue"),
    path("books/open-library/works/", open_library_works, name="open_library_works"),
    path("books/merge/", merge, name="merge"),
    path("books/<int:book_id>/open-library/", open_library, name="open_library"),
    path("books/classify/", classify_queue, name="classify_queue"),
    path("books/<int:book_id>/classify/", classify, name="classify"),
    path("books/<int:book_id>/classify/read/", classify_read, name="classify_read"),
    # The dev server is the only server: it also gives out the cover images.
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]
