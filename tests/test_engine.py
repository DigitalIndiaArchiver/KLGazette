import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gazette_db
from gazette_db import init_db, upsert_entries, get_stats


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "test.db")
        init_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_upsert_dedupes_by_identifier(self):
        conn = gazette_db.get_db(self.db)
        row = {"identifier": "in.gazette.example.2024-01-01.x", "date": "2024-01-01",
               "year": 2024, "title": "Example Gazette, Part I", "part": "I",
               "department": "", "series": "example", "ia_url": "https://archive.org/details/x"}
        upsert_entries(conn, [row, row])
        conn.commit(); conn.close()
        stats = get_stats(self.db)
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["by_year"][2024]["total"], 1)

    def test_stats_on_empty_db_do_not_crash(self):
        stats = get_stats(self.db)  # SUM() over no rows must coalesce to 0, not None
        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["live"], 0)


if __name__ == "__main__":
    unittest.main()
