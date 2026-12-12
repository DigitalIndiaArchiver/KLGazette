import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import gazette_db
import build_site


class TestBuildSite(unittest.TestCase):
    def test_build_with_seeded_db(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "seed.db"
            gazette_db.init_db(str(db))
            conn = gazette_db.get_db(str(db))
            gazette_db.upsert_entries(conn, [
                {"identifier": "in.gazette.example.2024-01-01.a", "date": "2024-01-01", "year": 2024,
                 "title": "Example Gazette, Part I", "part": "I", "department": "",
                 "series": "example", "ia_url": "https://archive.org/details/a"},
                {"identifier": "in.gazette.example.2024-01-02.b", "date": "2024-01-02", "year": 2024,
                 "title": "Example Gazette, Part II", "part": "II", "department": "Revenue",
                 "series": "example", "ia_url": "https://archive.org/details/b"},
            ])
            conn.commit(); conn.close()
            old = gazette_db.DB_PATH
            gazette_db.DB_PATH = db
            build_site.gazette_db.DB_PATH = db
            try:
                out = Path(d) / "_site"
                rc = build_site.main(["--out", str(out), "--artifacts", "none", "--no-probe"])
            finally:
                gazette_db.DB_PATH = old
                build_site.gazette_db.DB_PATH = old
            self.assertEqual(rc, 0)
            page = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("archive entries", page)
            self.assertTrue((out / "dashboard.html").exists())
            self.assertTrue((out / "llms.txt").exists())
            self.assertTrue((out / ".well-known" / "security.txt").exists())
            import json
            idx = json.loads((out / "search-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(idx), 2)


if __name__ == "__main__":
    unittest.main()
