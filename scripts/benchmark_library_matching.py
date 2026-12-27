"""Time duplicate checks against 10k synthetic titles without contacting any service.

Run PYTHONPATH=. python3 scripts/benchmark_library_matching.py from the checkout
under test. To compare another version, run this same file with PYTHONPATH set
to the other checkout. Compare returned IDs as well as elapsed times.
"""

import os
import random
import sqlite3
import statistics
import tempfile
import time
from contextlib import closing
from pathlib import Path


def make_items():
    rng = random.Random(113)
    words = """
        the of an dark lost first evening silver moon dusk spirit shadows forest court
        thief life silence missing war quiet winding sky mountain ocean spring story
        friend fire along rain nights rising secret time book following mirror cruel
        mind open door voices hidden alone summer magic lover ocean twilight brother
        land star old castle never dragon towers mother arms stardust trees away love
        king wind wild a river through breaking light cliff color shadow blood ash
        after dreams gold end candle frost sleeping garden road monsters knight memory
        third door
    """.split()
    items = []
    for i in range(10_000):
        title = " ".join(rng.choices(words, k=rng.randint(1, 7))).title()
        if i % 5 == 0:
            title += ": " + " ".join(rng.choices(words, k=3)).title()
        items.append(dict(id=i, title=title, author=f"Writer {rng.randrange(1000)}", series=""))
    return items


def benchmark(root: Path):
    for env in ("LOG_ROOT", "CONFIG_DIR", "INGEST_DIR", "TMP_DIR"):
        path = root / env
        path.mkdir()
        os.environ[env] = str(path)

    from shelfmark.core import calibre_library
    from shelfmark.core.audiobookshelf import ABSClient

    items = make_items()
    client = ABSClient()
    client._cache = items
    db = root / "library.db"
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.executescript("""
            CREATE TABLE books(id INTEGER PRIMARY KEY, title TEXT);
            CREATE TABLE authors(id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE books_authors_link(book INTEGER, author INTEGER);
        """)
        conn.executemany("INSERT INTO books VALUES (:id,:title)", items)
        conn.executemany("INSERT INTO authors VALUES (:id,:author)", items)
        conn.executemany("INSERT INTO books_authors_link VALUES (:id,:id)", items)
    os.environ["CALIBRE_LIBRARY_DB_PATH"] = str(db)
    queries = [
        ("The Forgotten Garden", "A. Morton"),
        ("The Last Letter", "Unknown"),
        ("Fall of the House of Usher", "E. Poe"),
        ("Moonless", "T. Smith"),
    ]
    for i in (2170, 3456, 4111, 6620, 7681, 9105):
        queries.append((items[i]["title"], items[i]["author"]))

    for label, find in (("Calibre", calibre_library.find_matches), ("ABS", client.find_matches)):
        start = time.perf_counter()
        find(*queries[0])
        print(f"{label} first lookup {(time.perf_counter() - start) * 1000:.2f} ms")
        elapsed = []
        for _ in range(3):
            start = time.perf_counter()
            ids = [[book["id"] for book in find(*query)] for query in queries]
            elapsed.append((time.perf_counter() - start) * 1000)
        print(f"{label} 10 warm lookups {statistics.median(elapsed):.2f} ms, IDs {ids}")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        benchmark(Path(directory))
