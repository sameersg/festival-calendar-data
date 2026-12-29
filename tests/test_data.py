"""Run with: python3 -m unittest discover tests"""
import csv, json, unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
load = lambda p: json.loads((ROOT / p).read_text())

class DataTest(unittest.TestCase):
    def test_dates_match_published_calendars(self):
        for year, ref in load("tests/reference.json").items():
            ours = load(f"data/dates/{year}.json")["festivals"]
            for fid, day in ref["dates"].items():
                with self.subTest(year=year, festival=fid):
                    self.assertEqual(ours[fid]["date"], f"{year}-{day}")

    def test_city_dates_stay_within_one_day(self):
        cities = {r["id"] for r in csv.DictReader(open(ROOT / "data/cities.csv"))}
        for year in (2027, 2028):
            for fid, f in load(f"data/dates/{year}.json")["festivals"].items():
                for city, day in f["cities"].items():
                    with self.subTest(year=year, festival=fid, city=city):
                        self.assertIn(city, cities)
                        gap = date.fromisoformat(day) - date.fromisoformat(f["date"])
                        self.assertEqual(abs(gap.days), 1)

    def test_every_festival_has_a_complete_story(self):
        ids = set(load("data/dates/2027.json")["festivals"]) - {"holika_dahan"}
        self.assertEqual(ids, {p.stem for p in (ROOT / "data/festivals").glob("*.json")})
        for fid in ids:
            f = load(f"data/festivals/{fid}.json")
            self.assertEqual(f["id"], fid)
            for lang in ("en", "hi"):
                for key in ("name", "summary", "story", "customs"):
                    self.assertTrue(f[lang][key].strip(), (fid, lang, key))

    def test_tithis_follow_each_other(self):
        rows = load("data/dates/tithi.json")["rows"]
        for a, b in zip(rows, rows[1:]):
            self.assertLess(a[0], b[0])
            self.assertEqual(b[1], a[1] % 30 + 1)

if __name__ == "__main__":
    unittest.main()
