from unittest.mock import patch

from shelfmark.metadata_providers import BookMetadata
from shelfmark.metadata_providers.hardcover import HardcoverProvider


def book(key, description="From search"):
    return BookMetadata(provider="hardcover", provider_id=str(key), title=f"Book {key}",
                        authors=["Writer"], description=description)


def row(key, position, name="Example"):
    return {"id": key, "headline": "Headline", "description": "Description",
            "featured_book_series": {"position": position,
                                     "series": {"name": name, "primary_books_count": 7}}}


def test_series_order_joins_by_id_filters_and_keeps_stable_ties():
    provider = HardcoverProvider(api_key="test")
    books = [book(3), book(2), book(1, None), book(4), book(5), book(6), book(7), book("invalid")]
    rows = [row(1, 1), row(2, 2), row(3, 2), row(4, None), row(5, 0, "Example II"),
            {"id": 6, "featured_book_series": None}]
    with patch.object(provider, "_execute_query", return_value={"books": rows}) as query:
        ordered = provider._apply_series_ordering(books, "example")
    query.assert_called_once()
    assert query.call_args.args[1]["details"] is True
    assert [b.provider_id for b in ordered] == ["1", "3", "2", "4"]
    assert ordered[0].description == "Headline\n\nDescription"
    assert ordered[1].description == "From search"
    assert all(b.series_count == 7 and b.series_name == "Example" for b in ordered)


def test_series_order_batches_unique_ids_and_preserves_duplicate_hits():
    provider = HardcoverProvider(api_key="test")
    books = [book(i) for i in range(1, 27)] + [book(1)]
    with patch.object(provider, "_execute_query", side_effect=[
        {"books": [row(i, i) for i in range(1, 26)]}, {"books": [row(26, 26)]}
    ]) as query:
        ordered = provider._apply_series_ordering(books, "Example")
    assert [c.args[1] for c in query.call_args_list] == [
        {"ids": list(range(1, 26)), "details": False}, {"ids": [26], "details": False}]
    assert len(ordered) == 27
    assert ordered[:2] == [books[0], books[-1]]
    assert "editions" not in query.call_args.args[0]


def test_series_order_does_not_fan_out_on_throttling():
    provider = HardcoverProvider(api_key="test")
    with patch.object(provider, "_execute_query", return_value=None) as query:
        assert provider._apply_series_ordering([book(1), book(2)], "Example") == []
    query.assert_called_once()
