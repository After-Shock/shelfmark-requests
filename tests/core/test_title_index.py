"""The fast candidate filter must never discard a title accepted by the fuzzy matcher."""

from itertools import product

from shelfmark.core.text_matching import TitleIndex, titles_match


def test_candidate_filter_includes_every_fuzzy_match_in_order():
    titles = [
        "", "!", "the", "the book", "Novel", "Hobbit", "The Hobbit",
        "The Hobbit (A Novel)", "The Hobbitt", "The Hobbit: Dramatised Edition",
        "Hot Mess: Diary of a Wimpy Kid (19)", "Diary of a Wimpy Kid 19 Hot Mess",
        "A Moon! Moon", "Moon", "A\tMoon", "Les Misérables", "Les Miserables",
        "Hello  World", "Hello World", "Echo Echo Echo", "Echo",
        # 23 matched characters out of 50 total is exactly the 0.92 threshold.
        "abcdefghijklmnopqrstuvw", "abcdefghijklmnopqrstuvw1234",
        "αβγδεζηθικλμνξοπρστυφχψ", "αβγδεζηθικλμνξοπρστυφχψ1234",
    ]
    titles.extend(" ".join(words) for words in product(("one", "the", "edition", "two"), repeat=3))
    index = TitleIndex()
    for i, title in enumerate(titles):
        index.add(i, title)
    for query in titles:
        expected = [i for i, title in enumerate(titles) if titles_match(query, title)]
        actual = [i for i in index.candidates(query) if titles_match(query, titles[i])]
        assert actual == expected, query


def test_filter_prunes_impossible_typos_even_when_lengths_and_word_counts_match():
    index = TitleIndex()
    for i in range(1000):
        index.add(i, f"Something {i:03}")
    assert index.candidates("Different XYZ") == []
