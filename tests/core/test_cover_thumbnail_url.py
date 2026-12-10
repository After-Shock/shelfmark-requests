from shelfmark.core.image_cache import thumbnail_cover_url


def test_thumbnail_cover_url_rewrites_known_providers_only():
    assert thumbnail_cover_url("https://covers.openlibrary.org/b/id/123-L.jpg") == (
        "https://covers.openlibrary.org/b/id/123-M.jpg"
    )
    assert thumbnail_cover_url("https://covers.z-lib.gd/covers400/collections/userbooks/ab.jpg") == (
        "https://covers.z-lib.gd/covers299/collections/userbooks/ab.jpg"
    )
    for url in (
        "https://covers.openlibrary.org/b/id/123-M.jpg",
        "https://evil.example/covers400/x-L.jpg",
        "https://assets.hardcover.app/edition/1/cover.jpg",
    ):
        assert thumbnail_cover_url(url) == url
