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


def test_shrink_cover_downscales_to_card_webp_and_passes_through_garbage():
    from io import BytesIO

    from PIL import Image

    from shelfmark.core.image_cache import shrink_cover

    buf = BytesIO()
    Image.new("RGB", (500, 750), (120, 30, 200)).save(buf, "JPEG", quality=95)
    small = shrink_cover(buf.getvalue())
    assert small[:4] == b"RIFF" and small[8:12] == b"WEBP"
    assert Image.open(BytesIO(small)).size == (240, 360)
    assert shrink_cover(b"not an image") == b"not an image"
